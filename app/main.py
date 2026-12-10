import re
import uvicorn
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.database import (
    DEFAULT_DB_PATH,
    get_connection,
    get_species_details,
    init_db,
    list_species,
)

APP_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(APP_DIR.parent / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_path = getattr(app.state, "db_path", DEFAULT_DB_PATH)
    init_db(db_path)
    yield


app = FastAPI(title="AnimalTranslator — Переводчик сигналов животных", lifespan=lifespan)
app.state.db_path = DEFAULT_DB_PATH


class AnalyzeRequest(BaseModel):
    species_id: str = Field(..., min_length=1)
    signal_type: str = Field(..., min_length=1)
    signal_text: str = Field(..., min_length=2, max_length=500)
    context_text: str = Field(default="", max_length=500)
    simulate_error: bool = Field(default=False)


class AdaptRequest(BaseModel):
    rule_id: str = Field(..., min_length=1)
    delta: float = Field(..., ge=-0.25, le=0.25)
    evidence: str = Field(..., min_length=5, max_length=400)
    note: str = Field(default="", max_length=300)


def normalize_tokens(text: str) -> List[str]:
    cleaned = re.sub(r"[^a-zа-яё0-9\s-]", " ", text.lower())
    return [t for t in cleaned.split() if len(t) >= 3]


def match_phrases(text: str, phrases: List[str]) -> List[str]:
    text_lower = text.lower()
    text_tokens = set(normalize_tokens(text_lower))
    matched: List[str] = []

    for phrase in phrases:
        p_lower = phrase.lower().strip()
        if not p_lower:
            continue
        if p_lower in text_lower:
            matched.append(phrase)
            continue
        p_tokens = normalize_tokens(p_lower)
        if p_tokens and any(
            any(pt[:5] == tt[:5] for tt in text_tokens) for pt in p_tokens
        ):
            matched.append(phrase)

    return matched


def get_confidence_methodology() -> Dict[str, str]:
    return {
        "formula": "Уверенность = (Базовый вес источника × 0.65) + Бонус признаков сигнала (до +0.25) + Бонус контекста (до +0.12) + Модальность (±0.05) + Адаптация (±0.25)",
        "meaning": "Показатель от 5% до 95% отражает степень соответствия введённого наблюдения зафиксированным в литературе признакам, а не абсолютную истину.",
        "limits": "Обратная связь пользователя ограничена диапазоном ±0.25, требует указания источника/обоснования и не меняет исходный научный текст.",
    }


def log_analysis(
    db_path: Path,
    species_id: str,
    signal_type: str,
    signal_text: str,
    context_text: str,
    status: str,
    top_rule_id: Optional[str],
    confidence: float,
) -> None:
    conn = get_connection(db_path)
    conn.execute(
        """
        INSERT INTO analysis_logs (
            created_at, species_id, signal_type, signal_text, context_text, status, top_rule_id, confidence
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            species_id,
            signal_type,
            signal_text,
            context_text,
            status,
            top_rule_id,
            confidence,
        ),
    )
    conn.commit()
    conn.close()


def evaluate_signal(
    species_id: str,
    signal_type: str,
    signal_text: str,
    context_text: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    details = get_species_details(species_id, db_path)
    if not details:
        raise HTTPException(status_code=404, detail="Выбранный вид животного не найден в базе.")

    species = details["species"]
    rules = details["rules"]
    sources = details["sources"]

    if not rules:
        log_analysis(
            db_path=db_path,
            species_id=species_id,
            signal_type=signal_type,
            signal_text=signal_text,
            context_text=context_text,
            status="insufficient_species_data",
            top_rule_id=None,
            confidence=0.0,
        )
        return {
            "status": "insufficient_data",
            "reason": f"В структурированной базе знаний пока отсутствуют проверенные этологические правила для вида «{species['name']}» ({species['latin_name']}).",
            "scientific_disclaimer": "Система не генерирует догадки при отсутствии рецензируемых источников.",
            "species": species,
            "input_summary": {
                "signal_type": signal_type,
                "signal_text": signal_text,
                "context_text": context_text or "Не указан",
            },
            "primary": None,
            "alternatives": [],
            "sources": sources,
            "confidence_methodology": get_confidence_methodology(),
        }

    scored_candidates: List[Dict[str, Any]] = []

    for rule in rules:
        matched_signal = match_phrases(signal_text, rule["keywords"])
        matched_context = match_phrases(context_text, rule["context_keywords"]) if context_text.strip() else []
        type_match = (
            signal_type.lower() == "любой"
            or rule["signal_type"].lower() == signal_type.lower()
        )

        if not matched_signal:
            continue

        base_w = float(rule["base_weight"])
        adapt_delta = float(rule["adaptation_delta"])

        signal_bonus = min(0.25, 0.12 + 0.065 * len(matched_signal))
        context_bonus = min(0.12, 0.06 * len(matched_context)) if matched_context else 0.0
        type_bonus = 0.05 if type_match else -0.05

        raw_score = (base_w * 0.65) + signal_bonus + context_bonus + type_bonus + adapt_delta
        confidence = round(max(0.05, min(0.95, raw_score)), 2)

        explanation_steps = [
            f"Базовый вес правила по источнику ({rule['source_authors']}, {rule['source_year']}): {round(base_w * 0.65, 2)}",
            f"Совпадение признаков сигнала ({', '.join(matched_signal)}): +{round(signal_bonus, 2)}",
            (
                f"Подтверждение контекстом ({', '.join(matched_context)}): +{round(context_bonus, 2)}"
                if matched_context
                else "Контекст не совпал или не указан: +0.00"
            ),
            (
                f"Совпадение модальности сигнала («{rule['signal_type']}»): +0.05"
                if type_match
                else f"Модальность в базе («{rule['signal_type']}») отличается от выбранной («{signal_type}»): -0.05"
            ),
        ]

        if adapt_delta != 0:
            sign = "+" if adapt_delta > 0 else ""
            explanation_steps.append(
                f"Пользовательская адаптация веса ({sign}{round(adapt_delta, 2)}): основание — «{rule['adaptation_evidence']}» (не является новым научным фактом)"
            )

        scored_candidates.append(
            {
                "rule_id": rule["id"],
                "title": rule["title"],
                "meaning": rule["meaning"],
                "signal_type": rule["signal_type"],
                "confidence": confidence,
                "confidence_percent": int(round(confidence * 100)),
                "base_weight": base_w,
                "adaptation_delta": adapt_delta,
                "is_adapted": adapt_delta != 0,
                "adaptation_evidence": rule["adaptation_evidence"],
                "adaptation_note": rule["adaptation_note"],
                "matched_signal": matched_signal,
                "matched_context": matched_context,
                "explanation_steps": explanation_steps,
                "source": {
                    "id": rule["source_id"],
                    "title": rule["source_title"],
                    "authors": rule["source_authors"],
                    "year": rule["source_year"],
                    "url": rule["source_url"],
                },
            }
        )

    scored_candidates.sort(key=lambda x: x["confidence"], reverse=True)

    if not scored_candidates:
        log_analysis(
            db_path=db_path,
            species_id=species_id,
            signal_type=signal_type,
            signal_text=signal_text,
            context_text=context_text,
            status="no_matching_signal",
            top_rule_id=None,
            confidence=0.0,
        )
        return {
            "status": "insufficient_data",
            "reason": f"Для вида «{species['name']}» не найдено достоверных совпадений по описанному сигналу «{signal_text}».",
            "scientific_disclaimer": "Чтобы избежать фантазий, система не подбирает случайную трактовку. Уточните характерные признаки или проверьте список правил вида.",
            "species": species,
            "input_summary": {
                "signal_type": signal_type,
                "signal_text": signal_text,
                "context_text": context_text or "Не указан",
            },
            "primary": None,
            "alternatives": [],
            "sources": sources,
            "confidence_methodology": get_confidence_methodology(),
        }

    primary = scored_candidates[0]
    alternatives = scored_candidates[1:]

    if not alternatives:
        for rule in rules:
            if rule["id"] == primary["rule_id"]:
                continue
            alt_conf = round(max(0.10, min(0.35, float(rule["base_weight"]) * 0.3)), 2)
            alternatives.append(
                {
                    "rule_id": rule["id"],
                    "title": rule["title"],
                    "meaning": rule["meaning"],
                    "signal_type": rule["signal_type"],
                    "confidence": alt_conf,
                    "confidence_percent": int(round(alt_conf * 100)),
                    "base_weight": float(rule["base_weight"]),
                    "adaptation_delta": float(rule["adaptation_delta"]),
                    "is_adapted": float(rule["adaptation_delta"]) != 0,
                    "adaptation_evidence": rule["adaptation_evidence"],
                    "adaptation_note": rule["adaptation_note"],
                    "matched_signal": list(),
                    "matched_context": list(),
                    "explanation_steps": [
                     "Альтернативная видовая гипотеза из базы знаний (прямых совпадений по ключевым словам сигнала не обнаружено)."
                    ],
                    "source": {
                        "id": rule["source_id"],
                        "title": rule["source_title"],
                        "authors": rule["source_authors"],
                        "year": rule["source_year"],
                        "url": rule["source_url"],
                    },
                }
            )

    log_analysis(
        db_path=db_path,
        species_id=species_id,
        signal_type=signal_type,
        signal_text=signal_text,
        context_text=context_text,
        status="matched",
        top_rule_id=primary["rule_id"],
        confidence=primary["confidence"],
    )

    return {
        "status": "matched",
        "reason": "Найдено совпадение с проверенными этологическими правилами для выбранного вида.",
        "scientific_disclaimer": "Трактовка является вероятностной оценкой на основе научных публикаций и зависит от точности описания контекста.",
        "species": species,
        "input_summary": {
            "signal_type": signal_type,
            "signal_text": signal_text,
            "context_text": context_text or "Не указан",
        },
        "primary": primary,
        "alternatives": alternatives,
        "sources": sources,
        "confidence_methodology": get_confidence_methodology(),
    }


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/species")
async def api_species(request: Request):
    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)
    return {"species": list_species(db_path)}


@app.get("/api/species/{species_id}")
async def api_species_detail(species_id: str, request: Request):
    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)
    details = get_species_details(species_id, db_path)
    if not details:
        raise HTTPException(status_code=404, detail="Вид не найден")
    return details


@app.post("/api/analyze")
async def api_analyze(payload: AnalyzeRequest, request: Request):
    if payload.simulate_error:
        raise HTTPException(
            status_code=503,
            detail="Тестовый сбой модуля анализа: источник знаний временно недоступен. Повторите запрос.",
        )
    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)
    return evaluate_signal(
        species_id=payload.species_id,
        signal_type=payload.signal_type,
        signal_text=payload.signal_text,
        context_text=payload.context_text,
        db_path=db_path,
    )


@app.post("/api/adapt")
async def api_adapt(payload: AdaptRequest, request: Request):
    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)
    conn = get_connection(db_path)
    rule = conn.execute(
        "SELECT * FROM interpretation_rules WHERE id = ?", (payload.rule_id,)
    ).fetchone()
    if not rule:
        conn.close()
        raise HTTPException(status_code=404, detail="Правило трактовки не найдено")

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    conn.execute(
        """
        UPDATE interpretation_rules
        SET adaptation_delta = ?, adaptation_evidence = ?, adaptation_note = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            round(payload.delta, 2),
            payload.evidence.strip(),
            payload.note.strip(),
            now_str,
            payload.rule_id,
        ),
    )
    conn.commit()
    conn.close()
    return {
        "ok": True,
        "message": "Параметр адаптации сохранён. Обратная связь зафиксирована как пользовательская гипотеза с указанием источника.",
        "rule_id": payload.rule_id,
        "adaptation_delta": round(payload.delta, 2),
    }


@app.post("/api/adapt/reset")
async def api_adapt_reset(request: Request):
    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)
    conn = get_connection(db_path)
    conn.execute(
        """
        UPDATE interpretation_rules
        SET adaptation_delta = 0.0, adaptation_evidence = '', adaptation_note = '', updated_at = ''
        """
    )
    conn.commit()
    conn.close()
    return {"ok": True, "message": "Все параметры адаптации сброшены до исходных научных весов."}


@app.get("/api/history")
async def api_history(request: Request):
    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)
    conn = get_connection(db_path)
    rows = conn.execute(
        """
        SELECT l.*, s.name AS species_name, s.icon AS species_icon
        FROM analysis_logs l
        LEFT JOIN species s ON l.species_id = s.id
        ORDER BY l.id DESC
        LIMIT 12
        """
    ).fetchall()
    conn.close()
    return {"history": [dict(r) for r in rows]}


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=5050, reload=True)
