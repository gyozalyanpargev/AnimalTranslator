import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "animal_translator.db"


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    conn = get_connection(db_path)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS species (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            latin_name TEXT NOT NULL,
            icon TEXT NOT NULL,
            summary TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sources (
            id TEXT PRIMARY KEY,
            species_id TEXT NOT NULL,
            title TEXT NOT NULL,
            authors TEXT NOT NULL,
            year INTEGER NOT NULL,
            publication TEXT NOT NULL,
            url TEXT NOT NULL,
            key_finding TEXT NOT NULL,
            FOREIGN KEY (species_id) REFERENCES species(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS interpretation_rules (
            id TEXT PRIMARY KEY,
            species_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            keywords_json TEXT NOT NULL,
            context_keywords_json TEXT NOT NULL,
            title TEXT NOT NULL,
            meaning TEXT NOT NULL,
            base_weight REAL NOT NULL DEFAULT 0.65,
            adaptation_delta REAL NOT NULL DEFAULT 0.0,
            adaptation_note TEXT DEFAULT '',
            adaptation_evidence TEXT DEFAULT '',
            updated_at TEXT DEFAULT '',
            FOREIGN KEY (species_id) REFERENCES species(id) ON DELETE CASCADE,
            FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS analysis_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            species_id TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            signal_text TEXT NOT NULL,
            context_text TEXT NOT NULL,
            status TEXT NOT NULL,
            top_rule_id TEXT,
            confidence REAL
        );
        """
    )

    # Проверяем, заполнена ли база
    count = cur.execute("SELECT COUNT(*) FROM species").fetchone()[0]
    if count == 0:
        seed_initial_data(conn)

    conn.commit()
    conn.close()


def seed_initial_data(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()

    species_data = [
        (
            "cat",
            "Домашняя кошка",
            "Felis catus",
            "🐱",
            "Коммуникация строится на вокализациях (направленных преимущественно на человека), положении ушей, хвоста и вибрисс.",
        ),
        (
            "dog",
            "Домашняя собака",
            "Canis lupus familiaris",
            "🐶",
            "Сложная система визуальных и акустических сигналов: латерализация виляния хвостом, позы примирения, высота и ритм лая.",
        ),
        (
            "crow",
            "Серая ворона / Врановые",
            "Corvus cornix / Corvidae",
            "🐦‍⬛",
            "Высокоразвитая акустическая и жестовая сигнализация: тревожные крики при обнаружении хищников, социальные позы и подражание.",
        ),
        (
            "bee",
            "Медоносная пчела",
            "Apis mellifera",
            "🐝",
            "Символическая коммуникация через виляющий и круговой танцы в улье, передающая направление и дистанцию до источника нектара.",
        ),
        (
            "dolphin",
            "Афалина (тест пустой базы)",
            "Tursiops truncatus",
            "🐬",
            "Контрольный вид без загруженных правил трактовки: используется для демонстрации честного отказа при нехватке данных.",
        ),
    ]

    cur.executemany(
        "INSERT INTO species (id, name, latin_name, icon, summary) VALUES (?, ?, ?, ?, ?)",
        species_data,
    )

    sources_data = [
        (
            "src_cat_bradshaw",
            "cat",
            "Cat Sense: How the New Feline Science Can Make You a Better Friend to Your Pet",
            "John Bradshaw",
            2013,
            "Basic Books / University of Bristol",
            "https://researchgate.net",
            "Вертикально поднятый хвост с загнутым кончиком у кошек служит дружелюбным приветственным сигналом при сближении.",
        ),
        (
            "src_cat_schotz",
            "cat",
            "Melody in Human–Cat Communication (Meowsic)",
            "Susanne Schötz",
            2017,
            "Lund University Phonetics",
            "https://lu.se",
            "Кошки модулируют интонацию мяуканья и мурлыканья с высокочастотным компонентом (solicitation purr), когда просят пищу или внимание.",
        ),
        (
            "src_cat_bennett",
            "cat",
            "Facial correlates of emotional behaviour in the domestic cat (Felis catus)",
            "V. Bennett, N. Gourkow, D. S. Mills",
            2017,
            "Behavioural Processes",
            "https://doi.org",
            "Прижатые в стороны или назад уши, расширенные зрачки и напряжённые вибриссы коррелируют со страхом и оборонительной реакцией.",
        ),
        (
            "src_dog_quaranta",
            "dog",
            "Asymmetric tail-wagging responses by dogs to different emotive stimuli",
            "A. Quaranta, M. Siniscalchi, G. Vallortigara",
            2007,
            "Current Biology",
            "https://doi.org",
            "Виляние хвостом с преобладанием правой стороны связано с положительным стимулом (хозяин), левой — с настороженностью и стрессом.",
        ),
        (
            "src_dog_rugaard",
            "dog",
            "On Talking Terms with Dogs: Calming Signals",
            "Turid Rugaas",
            2006,
            "Dogwise Publishing",
            "https://dogwise.com",
            "Зевание, облизывание носа и отворачивание головы вне контекста сна или еды являются сигналами примирения для снижения напряжения.",
        ),
        (
            "src_dog_pongracz",
            "dog",
            "Acoustic parameters of dog barks carry emotional information for humans",
            "P. Pongrácz, C. Molnár, Á. Miklósi",
            2005,
            "Applied Animal Behaviour Science",
            "https://doi.org",
            "Низкий, грубый и непрерывный лай сигнализирует об охране территории и угрозе; высокий отрывистый лай — об изоляции или игре.",
        ),
        (
            "src_crow_marzluff",
            "crow",
            "Lasting recognition of threatening people by wild American crows",
            "J. M. Marzluff, J. Walls, H. N. Cornell et al.",
            2010,
            "Animal Behaviour",
            "https://doi.org",
            "Резкое, частое и хриплое карканье с мобилизацией стаи служит сигналом тревоги при распознавании конкретного хищника или угрозы.",
        ),
        (
            "src_crow_pika",
            "crow",
            "The use of referential gestures in ravens (Corvus corax) in the wild",
            "S. Pika, T. Bugnyar",
            2011,
            "Nature Communications",
            "https://doi.org",
            "Демонстрация и протягивание несъедобных предметов клювом используется врановыми как референциальный жест для привлечения внимания партнёра.",
        ),
        (
            "src_bee_frisch",
            "bee",
            "The Dance Language and Orientation of Bees",
            "Karl von Frisch",
            1967,
            "Harvard University Press",
            "https://harvard.edu",
            "Виляющий танец в форме восьмёрки кодирует угол к солнцу (направление) и длительность виляющей фазы (расстояние > 50–100 м до корма).",
        ),
        (
            "src_bee_seeley",
            "bee",
            "Stop signals provide cross inhibition in collective decision-making by honeybee swarms",
            "T. D. Seeley et al.",
            2012,
            "Science",
            "https://doi.org",
            "Короткий вибрационный импульс с ударом головой (stop-signal) тормозит танец разведчиц при обнаружении опасности на источнике.",
        ),
    ]

    cur.executemany(
        """
        INSERT INTO sources (id, species_id, title, authors, year, publication, url, key_finding)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        sources_data,
    )

    rules_data = [
        (
            "rule_cat_tail_up",
            "cat",
            "src_cat_bradshaw",
            "поза",
            json.dumps(["хвост трубой", "поднятый хвост", "хвост вверх", "кончик загнут"], ensure_ascii=False),
            json.dumps(["встреча", "хозяин", "дверь", "сближение", "утро"], ensure_ascii=False),
            "Дружелюбное приветствие и готовность к контакту",
            "Вертикально поднятый хвост демонстрирует отсутствие агрессии и позитивный настрой при встрече.",
            0.78,
        ),
        (
            "rule_cat_purr_food",
            "cat",
            "src_cat_schotz",
            "звук",
            json.dumps(["мурлыканье", "мяуканье", "высокое мяу", "громко мурчит", "просит"], ensure_ascii=False),
            json.dumps(["миска", "еда", "кухня", "утро", "корм", "голод"], ensure_ascii=False),
            "Настойчивая просьба о корме или внимании (solicitation)",
            "Сочетание мурлыканья с высокочастотным тоном стимулирует реакцию заботы у человека.",
            0.74,
        ),
        (
            "rule_cat_ears_back",
            "cat",
            "src_cat_bennett",
            "поза",
            json.dumps(["прижатые уши", "уши назад", "уши в стороны", "шипение", "расширенные зрачки"],
                       ensure_ascii=False),
            json.dumps(["незнакомец", "ветеринар", "громкий звук", "другая кошка", "страх"], ensure_ascii=False),
            "Оборонительный страх и попытка избежать конфликта",
            "Кошка оценивает ситуацию как угрожающую и сигнализирует о готовности защищаться.",
            0.82,
        ),
        (
            "rule_dog_tail_right",
            "dog",
            "src_dog_quaranta",
            "движение",
            json.dumps(["виляет хвостом", "хвост вправо", "активно виляет", "расслабленный хвост"], ensure_ascii=False),
            json.dumps(["хозяин", "знакомый", "прогулка", "игра", "радость"], ensure_ascii=False),
            "Позитивное возбуждение и желание взаимодействовать",
            "Асимметричное виляние в правую сторону связано с положительным эмоциональным стимулом.",
            0.75,
        ),
        (
            "rule_dog_calming",
            "dog",
            "src_dog_rugaard",
            "поза",
            json.dumps(["зевает", "облизывает нос", "облизывается", "отворачивает голову"], ensure_ascii=False),
            json.dumps(["напряжение", "ругают", "объятия", "толпа", "незнакомец", "разговор"], ensure_ascii=False),
            "Сигнал примирения (снижение социального стресса)",
            "Собака испытывает дискомфорт от давления и пытается мирно разрядить обстановку.",
            0.72,
        ),
        (
            "rule_dog_low_bark",
            "dog",
            "src_dog_pongracz",
            "звук",
            json.dumps(["низкий лай", "рычание", "глухой лай", "непрерывный лай", "рычит"], ensure_ascii=False),
            json.dumps(["забор", "дверь", "чужой", "охрана", "ночь", "территория"], ensure_ascii=False),
            "Территориальное предупреждение об угрозе",
            "Низкочастотный сигнал используется для отпугивания нарушителя и защиты территории.",
            0.80,
        ),
        (
            "rule_crow_alarm",
            "crow",
            "src_crow_marzluff",
            "звук",
            json.dumps(["резкое карканье", "частое карканье", "хриплый крик", "тревожный крик", "каркает"],
                       ensure_ascii=False),
            json.dumps(["кошка", "хищник", "человек", "гнездо", "стая", "опасность"], ensure_ascii=False),
            "Сигнал тревоги и мобилизация сородичей",
            "Акустический маркер опасности, предупреждающий стаю о хищнике или угрожающем объекте.",
            0.81,
        ),
        (
            "rule_crow_object",
            "crow",
            "src_crow_pika",
            "движение",
            json.dumps(["показывает предмет", "держит в клюве", "протягивает ветку", "демонстрирует"],
                       ensure_ascii=False),
            json.dumps(["партнер", "другая птица", "весна", "игра", "общение"], ensure_ascii=False),
            "Референциальный жест для привлечения внимания",
            "Врановые используют демонстрацию предметов для инициирования социального контакта.",
            0.70,
        ),
        (
            "rule_bee_waggle",
            "bee",
            "src_bee_frisch",
            "движение",
            json.dumps(["виляющий танец", "восьмерка", "виляет брюшком", "танец по кругу"], ensure_ascii=False),
            json.dumps(["соты", "улей", "нектар", "цветы", "пыльца", "разведка"], ensure_ascii=False),
            "Передача координат богатого источника корма",
            "Угол пробежки задаёт азимут к солнцу, а длительность виляния — дистанцию до медоносов.",
            0.85,
        ),
        (
            "rule_bee_stop",
            "bee",
            "src_bee_seeley",
            "звук",
            json.dumps(["вибрационный сигнал", "удар головой", "стоп сигнал", "прерывает танец"], ensure_ascii=False),
            json.dumps(["опасность", "паук", "шершень", "теснота", "рой", "улей"], ensure_ascii=False),
            "Тормозящий сигнал об опасности или переполнении источника",
            "Рабочая пчела блокирует вербовку новых сборщиц на опасный или истощённый участок.",
            0.77,
        ),
    ]

    cur.executemany(
        """
        INSERT INTO interpretation_rules (
            id, species_id, source_id, signal_type, keywords_json, context_keywords_json,
            title, meaning, base_weight
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rules_data,
    )


def list_species(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute("SELECT * FROM species ORDER BY rowid ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_species_details(species_id: str, db_path: Path = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    sp = conn.execute("SELECT * FROM species WHERE id = ?", (species_id,)).fetchone()
    if not sp:
        conn.close()
        return None

    sources = conn.execute(
        "SELECT * FROM sources WHERE species_id = ? ORDER BY year DESC", (species_id,)
    ).fetchall()
    rules = conn.execute(
        """
        SELECT r.*, s.title AS source_title, s.authors AS source_authors, s.year AS source_year, s.url AS source_url
        FROM interpretation_rules r
        JOIN sources s ON r.source_id = s.id
        WHERE r.species_id = ?
        ORDER BY r.base_weight DESC
        """,
        (species_id,),
    ).fetchall()
    conn.close()

    parsed_rules = []
    for r in rules:
        d = dict(r)
        d["keywords"] = json.loads(d.pop("keywords_json"))
        d["context_keywords"] = json.loads(d.pop("context_keywords_json"))
        parsed_rules.append(d)

    return {
        "species": dict(sp),
        "sources": [dict(s) for s in sources],
        "rules": parsed_rules,
    }
