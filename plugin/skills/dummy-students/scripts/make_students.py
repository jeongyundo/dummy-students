"""국어 더미 학생 생성기. 설정은 ../config.json (학년, 등급제, 레벨표, 레벨당 인원, seed).

persona-hub(https://github.com/tencent-ailab/persona-hub)처럼 학생마다 짧은 자연어 `persona` 한 줄을 두고,
문제풀이·공부 습관·마음가짐과 오류 요인별 놓칠 확률을 구조화 속성으로 붙인다.
같은 설정이면 늘 같은 학생들이 나온다.  실행: python3 make_students.py
"""
import csv, json, math, random
from pathlib import Path
from statistics import mean

from simulate import FACTORS, MAX_MISS, standard_score

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
# 등급제별 백분위 컷(이 값보다 낮으면 한 등급 아래). 수능 9등급: 상위 4·11·23·40·60·77·89·96%, 내신 5등급: 상위 10·34·66·90%.
GRADE_CUTS = {"수능9": [96, 89, 77, 60, 40, 23, 11, 4], "내신5": [90, 66, 34, 10]}
GRADE_NAME = {"수능9": "모의고사", "내신5": "내신"}
OTHER = {"수능9": "내신5", "내신5": "수능9"}  # 이해를 돕는 환산 등급제
ATTITUDES = ("성실", "빈칸", "포기", "줄세우기")
PERSONA_FILE = Path(__file__).resolve().parent.parent / "data" / "personas.json"  # Claude가 다시 쓴 소개글


def check_config(cfg):
    """config.json은 사용자가 손으로 고치는 파일이라, 잘못 쓴 곳을 사람이 읽을 수 있는 말로 알려 준다."""
    problems = []
    if cfg.get("등급제") not in GRADE_CUTS:
        problems.append(f"등급제는 {list(GRADE_CUTS)} 중 하나여야 해요 (지금: {cfg.get('등급제')!r}).")
    if not isinstance(cfg.get("레벨당 인원"), int) or not 1 <= cfg["레벨당 인원"] <= 50:
        problems.append("레벨당 인원은 1~50 사이 정수여야 해요.")
    levels = cfg.get("레벨") or []
    if len(levels) < 2:
        problems.append("레벨은 2개 이상이어야 해요.")
    for i, lv in enumerate(levels, 1):
        for key in ("백분위", "예상 원점수"):
            r = lv.get(key)
            if not (isinstance(r, list) and len(r) == 2 and all(isinstance(x, (int, float)) for x in r) and 0 <= r[0] <= r[1] <= 100):
                problems.append(f"레벨 {i}의 {key}는 [낮은 값, 높은 값] (0~100) 이어야 해요.")
        if not lv.get("상태"):
            problems.append(f"레벨 {i}에 '상태' 한 줄이 없어요.")
        att = lv.get("응시 태도", {"성실": 1})
        if not (isinstance(att, dict) and att and set(att) <= set(ATTITUDES)
                and all(isinstance(v, (int, float)) and v >= 0 for v in att.values()) and sum(att.values()) > 0):
            problems.append(f"레벨 {i}의 응시 태도는 {list(ATTITUDES)} 중에서 고른 {{이름: 비율}} 이어야 해요.")
    if len(levels) * cfg.get("레벨당 인원", 0) > 600:
        problems.append("학생이 600명을 넘으면 이름이 모자라요. 레벨 수나 인원을 줄여 주세요.")
    if problems:
        raise SystemExit("config.json 확인이 필요해요:\n- " + "\n- ".join(problems))


check_config(CFG)
SEED, YEAR, PER, SYSTEM = CFG["seed"], CFG["학년"], CFG["레벨당 인원"], CFG["등급제"]
LEVELS = {i: lv for i, lv in enumerate(CFG["레벨"], 1)}
N_LV = len(LEVELS)
ID_PREFIX = {"고1": "G1", "고2": "G2", "고3": "G3"}.get(YEAR, "S")


def grade_of(percentile, system=None):
    return 1 + sum(percentile < c for c in GRADE_CUTS[system or SYSTEM])

SKILLS = ["어휘력", "독해 속도", "사실적 이해", "추론·비판", "문학 감상", "문법(언어와 매체)", "정확도(실수 관리)", "시간 관리"]

# 습관 풀: [하위권, 중위권, 상위권] (9레벨이면 1~3, 4~6, 7~9)
READING = [
    ["첫 문단만 읽고 바로 문제로 넘어간다.", "눈으로 글자만 훑어서 읽고 나면 기억나는 게 없다.", "모르는 단어가 나오면 거기서 멈춰 버린다.", "긴 지문은 보자마자 건너뛴다."],
    ["문제부터 보고 지문에서 답이 있을 만한 곳만 찾는다.", "밑줄은 많이 긋지만 무엇이 중요한지 구분하지 못한다.", "한 번 다 읽고 문제마다 처음부터 다시 찾는다.", "문단 첫 문장만 꼼꼼히 읽는다."],
    ["문단마다 핵심을 한 줄로 요약하며 읽는다.", "개념 정의와 대비·인과 구조에 표시하며 읽는다.", "읽으면서 나올 문제를 미리 예상한다.", "<보기>를 먼저 보고 지문에서 확인할 기준을 정한다."],
]
CHOICE = [
    ["선지를 끝까지 안 읽고 익숙한 단어가 보이면 고른다.", "근거 없이 느낌으로 고른다.", "가장 긴 선지를 고르는 버릇이 있다."],
    ["두 개로 좁힌 뒤 늘 틀린 쪽을 고른다.", "선지 일부만 맞아도 맞다고 판단한다.", "지문 근거를 찾긴 하지만 시간이 오래 걸린다.", "'항상', '반드시' 같은 단어만 보고 지운다."],
    ["선지를 쪼개 각 부분을 지문과 대조한다.", "오답 선지의 틀린 지점을 정확히 짚는다.", "정답을 고른 뒤 나머지 선지가 왜 틀렸는지도 확인한다."],
]
TIMING = [
    ["앞 지문에서 시간을 다 쓰고 뒤는 찍는다.", "시간을 전혀 의식하지 않는다.", "20분쯤 지나면 집중이 끊겨 멍해진다."],
    ["어려운 문제에 매달리다 시간이 부족하다.", "문학은 빠르지만 독서에서 시간이 무너진다.", "시계를 너무 자주 봐서 오히려 조급해진다."],
    ["세트별 목표 시간을 정해 두고 지킨다.", "10분 남기고 검토까지 마친다.", "어려운 세트는 표시하고 맨 뒤로 미룬다."],
]
STUCK = [
    ["바로 포기하고 엎드린다.", "아무 번호나 찍고 넘어간다.", "옆 사람이나 선생님 눈치를 본다."],
    ["표시만 하고 넘어갔다가 다시 보지 않는다.", "답지를 바로 펼쳐 본다.", "한 문제에 10분 넘게 붙잡고 있다."],
    ["표시해 두고 끝나고 다시 푼다.", "근거가 약한 선지부터 지운다.", "발문을 다시 읽고 무엇을 묻는지부터 확인한다."],
]
REVIEW = [
    ["채점만 하고 끝낸다.", "틀린 문제를 다시 보지 않는다.", "점수만 확인하고 시험지를 버린다."],
    ["틀린 문제의 해설만 읽고 넘어간다.", "오답노트를 쓰지만 문제를 옮겨 적기만 한다.", "틀린 문제를 답을 외운 채로 다시 푼다."],
    ["틀린 이유를 한 문장으로 적는다.", "일주일 뒤 같은 지문을 다시 풀어 본다.", "맞힌 문제도 근거가 약했으면 다시 본다."],
]
QUESTION = [
    ["모르는 게 있어도 먼저 묻지 않는다.", "'다 모르겠어요'라고만 한다.", "정답 번호만 묻는다."],
    ["해설을 듣고 '아~' 하지만 다시 물으면 설명하지 못한다.", "어디서 막혔는지는 말하지만 이유는 설명하지 못한다.", "비슷한 문제를 더 달라고 한다."],
    ["왜 그 선지가 틀렸는지 구체적으로 묻는다.", "선생님 해설에 반론을 건다.", "자기 풀이 과정을 먼저 설명하고 확인받는다."],
]
SPEECH = [
    ["…잘 모르겠어요.", "아 이거 왜 해요?", "그냥 3번이요.", "네… (사실 이해 못 함)", "쌤 이거 시험에 나와요?"],
    ["2번이랑 4번 중에 고민했는데요…", "아 맞다, 알았는데 실수했어요.", "해설 보면 이해되는데 혼자는 못 하겠어요.", "이거 근거가 몇 문단에 있어요?"],
    ["3번 선지 뒷부분이 2문단이랑 안 맞아서 지웠어요.", "근데 이렇게도 해석할 수 있지 않아요?", "이 유형은 <보기>를 먼저 보는 게 나아요?", "시간 재고 다시 풀어 볼게요."],
]
# 오답 유형: (하위, 중위, 상위) 가중치
ERRORS = {
    "어휘 뜻을 몰라 문장 이해에 실패": (5, 2, 0.5),
    "지문 내용을 잘못 기억함": (4, 3, 1),
    "시간 부족으로 끝까지 못 풂": (5, 3, 1),
    "발문(맞는 것/틀린 것)을 거꾸로 읽음": (3, 3, 1),
    "선지 일부만 맞는데 맞다고 판단": (2, 5, 2),
    "<보기> 적용 실패": (1, 4, 3),
    "문학 시어·화자 상황 오해": (3, 4, 2),
    "문법 개념 혼동": (3, 4, 2),
    "지문에 없는 내용까지 추론함": (1, 2, 4),
    "검토하다 맞은 답을 고쳐서 틀림": (0.5, 2, 4),
    "고난도 세트 하나에 시간을 몰아 씀": (0.5, 2, 4),
}

SURNAMES = list("김이박최정강조윤장임한오서신권황안송전홍")
MALE = ["민준", "서준", "도윤", "예준", "시우", "하준", "주원", "지호", "지후", "준우", "현우", "준서", "도현", "건우", "우진", "선우", "유준", "연우", "은우", "이준"]
FEMALE = ["서연", "서윤", "지우", "서현", "하은", "하윤", "민서", "지유", "윤서", "채원", "지민", "수아", "지아", "다은", "예은", "수빈", "소율", "예린", "시은", "가은"]
PERSONALITY = ["말수가 적고 내성적인", "장난이 많고 수다스러운", "완벽주의적인", "느긋하고 태평한", "승부욕이 강한", "산만하지만 눈치 빠른",
               "성실하지만 요령이 없는", "자존심이 센", "쉽게 불안해하는", "호기심이 많은", "겉으론 무심한 척하는", "예의 바르지만 소극적인"]
INTERESTS = ["축구", "농구", "야구", "롤(LoL)", "발로란트", "마인크래프트", "아이돌 덕질", "웹툰", "애니메이션", "유튜브 쇼츠", "요리", "패션",
             "헬스", "K-드라마", "범죄 다큐", "판타지 소설", "SF 영화", "힙합", "밴드 음악", "그림 그리기", "주식 뉴스", "반려동물", "여행 브이로그",
             "댄스", "사진", "보드게임"]
CAREERS = ["의사", "간호사", "교사", "경찰", "소방관", "프로게이머", "유튜버", "웹툰 작가", "개발자", "변호사", "공무원", "승무원", "요리사",
           "운동선수", "디자이너", "기자", "심리상담사", "아이돌", "건축가", "수의사", "방송 PD", "회계사", "아직 못 정함"]
TRACK = ["문과 성향", "이과 성향", "예체능", "미정"]
LEARNING_STYLE = ["도식·그림으로 정리해야 이해된다", "구체적인 예시를 들어야 이해된다", "말로 설명을 들어야 이해된다",
                  "직접 써 보고 풀어 봐야 이해된다", "반복해서 외워야 안심한다"]
MOTIVATION = ["부모님이 시켜서", "내신 등급을 올리려고", "목표 대학 때문에", "국어가 재밌어서", "친구에게 지기 싫어서", "특별한 이유 없음", "수시 최저 맞추려고"]
FEEDBACK = ["지적받으면 바로 기가 죽는다", "듣는 척만 하고 흘려듣는다", "칭찬하면 확 살아난다", "논리적으로 설명하면 수긍한다",
            "자기 방식을 쉽게 바꾸지 않는다", "혼나면 오히려 오기가 생긴다"]
DISTRACTION = ["스마트폰·숏폼", "학원 숙제 과다", "수면 부족", "게임", "운동부 활동", "아르바이트", "가정 사정", "연애", "없음"]


# 습관·오답 유형 문구(부분 일치) → 그 학생이 더 잘 놓치게 되는 오류 요인
BOOST = {
    "어휘 뜻을 몰라": ["어휘-한자어·개념어", "어휘-유의 표현"], "모르는 단어가 나오면": ["어휘-한자어·개념어"],
    "잘못 기억함": ["과정-지문 재확인"], "기억나는 게 없다": ["과정-지문 재확인", "문장-긴 문장"], "느낌으로 고른다": ["과정-지문 재확인"],
    "시간 부족": ["과정-시간·집중"], "시간을 몰아": ["과정-시간·집중"], "집중이 끊겨": ["과정-시간·집중"], "시간을 다 쓰고": ["과정-시간·집중"],
    "거꾸로 읽음": ["과정-발문"], "일부만 맞": ["관계-부분 일치"], "<보기> 적용 실패": ["추론-보기 적용"],
    "시어·화자": ["문학-시어·화자", "문학-표현법"], "문법 개념 혼동": ["문법-개념"], "없는 내용까지 추론": ["추론-없는 내용"],
    "고쳐서 틀림": ["과정-단순 실수"], "끝까지 안 읽고": ["과정-선지 끝까지"], "가장 긴 선지": ["추론-없는 내용"],
    "첫 문단만": ["추론-문단 통합"], "첫 문장만": ["추론-문단 통합", "문장-연결 표현"], "'항상', '반드시'": ["관계-정도·범위"],
}


# 나중에 넣은 요인. 먼저 있던 요인의 난수 순서가 바뀌면 기존 학생의 약점이 통째로 달라져 Claude가 쓴 소개글을 못 쓰게 되므로, 맨 뒤에 따로 뽑는다.
ADDED = ("관계-수량 관계", "추론-글 구조", "문학-고전 어휘·문체", "관계-예외", "관계-중간 단계", "관계-요소·기능", "추론-입장 분류", "추론-핵심 정보", "추론-전제·결론",
         "관계-양상", "관계-필요·충분", "추론-정의·특성", "추론-개념 구분")  # 새 요인은 늘 맨 뒤에 붙인다
# 습관(BOOST)은 먼저 있던 요인에만 걸 수 있다. 나중 요인은 습관을 반영한 뒤에 뽑기 때문이다.
assert not {f for fs in BOOST.values() for f in fs} & set(ADDED), "BOOST에 나중에 넣은 요인이 있으면 학생을 만들 수 없다"


def miss_probs(rng, skills, habits):
    """오류 요인별 놓칠 확률(배율 맞추기 전). 능력치가 낮을수록 크고, 습관과 개인 구멍으로 학생마다 모양이 달라진다."""
    base = lambda f: ((100 - skills[FACTORS[f][0]]) / 100) ** 2.25 * FACTORS[f][1] * math.exp(rng.gauss(0, 0.25))
    first = [f for f in FACTORS if f not in ADDED]
    m = {f: base(f) for f in first}
    for key, factors in BOOST.items():
        if key in habits:
            for f in factors:
                m[f] = m[f] * 1.6 + 0.05 * FACTORS[f][1]
    for f in rng.sample(first, 3):  # 개인 구멍: 레벨과 상관없이 유독 약한 곳(조사, 안긴문장 등)
        m[f] = m[f] * 1.8 + 0.08 * FACTORS[f][1]
    for f in rng.sample(first, 2):  # 개인 강점
        m[f] *= 0.5
    for f in ADDED:  # 구멍·강점이 될 확률은 먼저 있던 요인과 같게(3/n, 2/n). n을 고정해야 요인을 더 넣어도 앞의 결과가 안 바뀐다
        m[f], r = base(f), rng.random() * len(first)
        m[f] = m[f] * 1.8 + 0.08 * FACTORS[f][1] if r < 3 else m[f] * 0.5 if r < 5 else m[f]
    return m


def calibrate(st, raw):
    """기준 시험(수능 구성 45문항)의 기대 점수가 '예상 원점수'와 같아지도록 놓칠 확률 전체에 한 배율을 곱한다."""
    target = min(0.985, st["성적"]["예상 원점수"] / 100)  # 100점 기대는 낼 수 없어 98.5에서 멈춘다
    lo, hi = 0.0, 8.0
    for _ in range(24):
        mid = (lo + hi) / 2
        st["오류 확률"] = {f: round(min(MAX_MISS, v * mid), 3) for f, v in raw.items()}
        lo, hi = (mid, hi) if standard_score(st) > target else (lo, mid)
    t = st["응시 태도"]
    score = standard_score(st)
    if t["유형"] == "포기" and score > target + 0.01:  # 실력을 바닥까지 내려도 점수가 남으면 더 일찍 포기하게 한다
        t["포기 지점"] = round(max(0.02, t["포기 지점"] * target / score), 2)


def rel(lv):
    """레벨을 0(최하)~1(최상) 사이로 바꾼다. 레벨 수가 달라도 같은 규칙이 통하게 하려는 것."""
    return (lv - 1) / (N_LV - 1)


def tier(lv):
    return 0 if rel(lv) <= 0.25 else 1 if rel(lv) <= 0.7 else 2


def pick(pool, lv):
    t = tier(lv)
    if random.random() < 0.15:  # 레벨과 어긋나는 습관도 섞어 현실감을 준다
        t = min(2, max(0, t + random.choice((-1, 1))))
    return random.choice(pool[t])


def errors(lv, k=2):
    pool = dict(ERRORS)
    out = []
    for _ in range(k):
        name = random.choices(list(pool), [w[tier(lv)] for w in pool.values()])[0]
        out.append(name)
        pool.pop(name)
    return out


def scale(lv, lo, hi, jitter):
    """최하 레벨→lo, 최상 레벨→hi 사이 값에 흔들림을 준다."""
    return lo + (hi - lo) * (lv - 1) / (N_LV - 1) + random.uniform(-jitter, jitter)


def make(lv, n, used_names):
    (p_lo, p_hi), (r_lo, r_hi), state = LEVELS[lv]["백분위"], LEVELS[lv]["예상 원점수"], LEVELS[lv]["상태"]
    grade = grade_of((p_lo + p_hi) / 2)  # 레벨 하나에 등급 하나: 백분위 범위의 가운데로 정한다
    attitudes = LEVELS[lv].get("응시 태도", {"성실": 1})
    sex = random.choice(["남", "여"])
    while (name := random.choice(SURNAMES) + random.choice(MALE if sex == "남" else FEMALE)) in used_names:
        pass
    used_names.add(name)

    strong, weak = random.sample(SKILLS, 2)
    skills = {}
    for s in SKILLS:
        # 레벨 평균(최하 12 → 최상 88.5) + 흔들림(표준편차 6) + 무작위 강점 +14 / 약점 −14
        v = 12 + (lv - 1) * 76.5 / (N_LV - 1) + random.gauss(0, 6) + (14 if s == strong else -14 if s == weak else 0)
        skills[s] = max(0, min(100, round(v)))
    strong, weak = max(skills, key=skills.get), min(skills, key=skills.get)  # 흔들림 뒤 실제 최고·최저로 확정

    personality, interests, career = random.choice(PERSONALITY), random.sample(INTERESTS, 2), random.choice(CAREERS)
    errs = errors(lv)

    st = {
        "id": f"{ID_PREFIX}-L{lv:02d}-{n:02d}",
        "persona": "",
        "기본정보": {"이름": name, "학년": YEAR, "성별": sex, "성격": personality, "관심사": interests,
                 "장래 희망": career, "계열": random.choice(TRACK), "이해 방식": random.choice(LEARNING_STYLE)},
        "성적": {"레벨": lv, "레벨 수": N_LV, "등급제": SYSTEM, "등급": grade, "백분위": random.randint(p_lo, p_hi),
               "예상 원점수": random.randint(r_lo, r_hi), "현재 상태": state, "강점": strong, "약점": weak},
        "능력치": skills,
        "문제풀이": {"지문 읽기": pick(READING, lv), "선지 판단": pick(CHOICE, lv), "시간 관리": pick(TIMING, lv),
                 "막혔을 때": pick(STUCK, lv), "주요 오답 유형": errs},
        "공부 습관": {"주간 국어 자습(시간)": max(0, round(scale(lv, 0.5, 9, 2))),
                  "집중 지속(분)": max(5, round(scale(lv, 12, 70, 10))),
                  "숙제 완수율(%)": max(0, min(100, round(scale(lv, 35, 95, 20)))),
                  "복습 방식": pick(REVIEW, lv), "질문 방식": pick(QUESTION, lv)},
        "마음가짐": {"동기": random.choice(MOTIVATION), "국어 자신감(1~5)": max(1, min(5, round(scale(lv, 1, 4.6, 1.2)))),
                 "시험 불안(1~5)": random.randint(1, 5), "피드백 반응": random.choice(FEEDBACK),
                 "방해 요인": random.choice(DISTRACTION)},
        "말투 예시": pick(SPEECH, lv),
    }
    g = st["성적"]
    g[f"{GRADE_NAME[OTHER[SYSTEM]]} 환산 등급"] = grade_of(g["백분위"], OTHER[SYSTEM])  # 이해를 돕는 환산값
    # 여기부터는 학생별 전용 난수를 쓴다(위쪽 항목이 바뀌지 않게).
    rng = random.Random(f"{SEED}|{st['id']}")
    st["찍기"] = {"모를 때 O 고를 확률": round(rng.uniform(0.7, 0.95), 2),
                "지울 수 있는 오답 수": round(max(0, min(3, 2.2 * rel(lv) + rng.uniform(-0.4, 0.4))), 1)}
    kind = rng.choices(list(attitudes), list(attitudes.values()))[0]
    st["응시 태도"] = {"유형": kind, **{
        "성실": {},
        "빈칸": {"빈칸 확률": round(rng.uniform(0.5, 0.9), 2)},
        "포기": {"포기 지점": round(rng.uniform(0.15, 0.6), 2)},
        "줄세우기": {"줄세우기 시작": round(rng.uniform(0, 0.3), 2), "줄세우기 번호": rng.randint(1, 5),
                 "줄세우기 OX": rng.choice("OOX")},
    }[kind]}
    raw = miss_probs(rng, skills, " ".join([*errs, *(v for v in st["문제풀이"].values() if isinstance(v, str))]))
    calibrate(st, raw)
    st["두드러진 약점"] = sorted(raw, key=raw.get, reverse=True)[:4]  # 하위권은 확률이 상한에 몰려서, 배율 전 값으로 순위를 낸다
    st["persona"] = template_persona(st, errs)
    return st


ATTITUDE_TEXT = {"빈칸": "시험에서 모르는 문항은 찍지 않고 빈칸으로 둔다.",
                 "포기": "시험 중간에 엎드려 버려서 뒤쪽 문항은 손도 대지 않는다.",
                 "줄세우기": "시험지를 받으면 몇 문제만 보다가 한 번호로 줄을 세워 찍는다."}


def template_persona(st, errs):
    b, g = st["기본정보"], st["성적"]
    other = next(k for k in g if k.endswith("환산 등급"))
    text = (f"{b['성격']} {b['학년']} {b['성별']}학생 {b['이름']}. {b['관심사'][0]}·{b['관심사'][1]}에 빠져 있고 "
            f"장래 희망은 '{b['장래 희망']}'. 국어 {GRADE_NAME[g['등급제']]} {g['등급']}등급({other.replace(' 등급', '')} {g[other]}등급, "
            f"레벨 {g['레벨']}/{g['레벨 수']})으로 {g['현재 상태']} 강점은 {g['강점']}, 약점은 {g['약점']}이고 "
            f"가장 자주 틀리는 이유는 '{errs[0]}'이다. 특히 '{st['두드러진 약점'][0]}', '{st['두드러진 약점'][1]}'에서 잘 놓친다.")
    return text + (" " + ATTITUDE_TEXT[st["응시 태도"]["유형"]] if st["응시 태도"]["유형"] in ATTITUDE_TEXT else "")


def fingerprint(st):
    """Claude가 쓴 소개글이 지금 학생과 맞는지 확인하는 열쇠. 설정을 바꿔 학생이 달라지면 템플릿 소개글로 돌아간다."""
    b, g = st["기본정보"], st["성적"]
    return "|".join(map(str, [b["이름"], b["성격"], *b["관심사"], b["장래 희망"], g["레벨"], g["등급"],
                              g["강점"], g["약점"], *st["두드러진 약점"][:2], st["응시 태도"]["유형"]]))


def apply_written_personas(students):
    """data/personas.json({id: {"열쇠": ..., "persona": ...}})에 열쇠가 맞는 소개글이 있으면 그것을 쓴다."""
    try:
        written = json.loads(PERSONA_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        written = {}
    used = 0
    for st in students:
        w = written.get(st["id"]) or {}
        ok = w.get("열쇠") == fingerprint(st) and bool(w.get("persona"))
        if ok:
            st["persona"], used = w["persona"], used + 1
        st["persona 출처"] = "Claude" if ok else "템플릿"
    return used


def flatten(row):
    flat = {"id": row["id"]}
    for sec, val in row.items():
        if isinstance(val, dict):
            for k, v in val.items():
                flat[f"{sec}.{k}"] = " / ".join(v) if isinstance(v, list) else v
        elif sec != "id":
            flat[sec] = " / ".join(val) if isinstance(val, list) else val
    return flat


def main():
    random.seed(SEED)
    used = set()
    students = [make(lv, n, used) for lv in LEVELS for n in range(1, PER + 1)]

    written = apply_written_personas(students)
    # 자체 점검: 인원 수, id 중복 없음, 레벨이 오를수록 평균 능력치도 오른다
    total = N_LV * PER
    assert len(students) == total and len({s["id"] for s in students}) == total
    avg = [mean(v for s in students if s["성적"]["레벨"] == lv for v in s["능력치"].values()) for lv in LEVELS]
    assert all(a < b for a, b in zip(avg, avg[1:])), f"레벨이 올라도 평균 능력치가 안 오르는 곳이 있어요: {avg}"

    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    with open(out / "students.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(s, ensure_ascii=False) + "\n" for s in students)
    rows = [flatten(s) for s in students]
    with open(out / "students.csv", "w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig: 엑셀 한글 깨짐 방지
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))  # 응시 태도마다 항목이 달라서 모두 모은다
        w.writeheader()
        w.writerows(rows)
    print(f"{YEAR} 학생 {total}명 (레벨 {N_LV}개 × {PER}명) → {out / 'students.jsonl'}")
    print("레벨별 평균 능력치:", [round(a) for a in avg])
    print(f"Claude가 쓴 소개글: {written}명 / 나머지는 템플릿")


if __name__ == "__main__":
    main()
