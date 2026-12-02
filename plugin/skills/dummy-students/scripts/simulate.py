"""더미 학생이 문항을 맞힐 확률을 계산하고, 주사위를 굴려 맞음/틀림과 고를 답을 미리 정한다.

학생마다 '오류 요인별 놓칠 확률'이 있고, 문항마다 '요구하는 요인'이 있다.
  풀어낼 확률 = Π(1 − 놓칠 확률 × 문항 가중치)
  맞힐 확률   = 풀어낼 확률 + (1 − 풀어낼 확률) × 찍어서 맞힐 확률
하위권 일부는 '응시 태도'(빈칸·포기·줄세우기) 때문에 찍기 점수 아래로도 내려간다.
맞고 틀림이 여기서 정해지므로, 학생을 연기하는 모델이 실력을 낮추지 못해도 정답률이 부풀지 않는다.

사용:
  python3 simulate.py --요인                                    요인 이름과 뜻 보기
  python3 simulate.py 문항.json --저장 결과.json                 하·중·상 레벨의 첫 번째 학생으로 계산
  python3 simulate.py 문항.json --모드 숙제                      시간 압박 없이 계산(기본은 시험)
시험 모드에서는 뒤쪽 문항일수록, 독해 속도가 느린 학생일수록 '문장-' 요인을 더 놓친다.
  python3 simulate.py 문항.json --레벨 2,5,8 / --학생 G2-L03-05,G2-L03-06 / --전체
  python3 simulate.py 문항.json --등급컷 2025화작              실제 등급컷에 맞춰 시험 난이도 배율을 찾고 계산(equating)
  python3 simulate.py 문항.json --난이도 0.7                    알고 있는 난이도 배율로 계산(1보다 작으면 쉬운 시험)
  python3 simulate.py --점검                                     자체 점검
--회차 N 을 바꾸면 주사위를 다시 굴린다(같은 회차면 늘 같은 결과).

문항 파일 형식은 ../references/question-format.md, 요인 붙이는 법은 ../references/factors.md.
"""
import argparse, json, random, sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
STUDENTS = HERE.parent / "data" / "students.jsonl"
FACTOR_DOC = HERE.parent / "references" / "factors.md"
CUTS_FILE = HERE.parent / "data" / "수능_등급컷.json"

# 오류 요인: (관련 능력치, 기본 크기, 설명). 기본 크기가 작을수록 원래 덜 일어나는 실수다.
FACTORS = {
    "어휘-한자어·개념어": ("어휘력", 1, "한자어·개념어의 뜻을 몰라 문장을 이해하지 못한다"),
    "어휘-유의 표현": ("어휘력", 1, "바꿔 말한 표현이 같은 뜻인 줄 모른다"),
    "어휘-반의어": ("어휘력", 1, "반대말로 바뀐 것을 알아채지 못한다"),
    "문장-사실 대조": ("사실적 이해", 1, "선지의 낱말이 지문과 달라진 것을 맞춰 보지 못한다"),
    "문장-긴 문장": ("사실적 이해", 1, "긴 문장에서 주어와 서술어를 놓친다"),
    "문장-안긴문장": ("사실적 이해", 1, "안긴문장(꾸미는 절·인용절)이 무엇을 꾸미는지 놓친다"),
    "문장-조사": ("정확도(실수 관리)", 1, "조사(만·도·까지, 에·에서, 이·가↔을·를)가 바뀐 것을 놓친다"),
    "문장-부정 표현": ("정확도(실수 관리)", 1, "부정(않다·없다·못)과 이중 부정을 놓친다"),
    "문장-지시어": ("사실적 이해", 1, "'이것·그·이는'이 가리키는 대상을 놓친다"),
    "문장-연결 표현": ("사실적 이해", 1, "연결 어미·접속어(-면, -더라도, 그러나, 따라서)를 놓친다"),
    "관계-인과": ("추론·비판", 1, "원인과 결과가 뒤바뀐 것을 알아채지 못한다"),
    "관계-조건": ("추론·비판", 1, "조건이 빠지거나 바뀐 것을 놓친다"),
    "관계-순서": ("사실적 이해", 1, "순서·과정·방향이 바뀐 것을 놓친다"),
    "관계-비교": ("사실적 이해", 1, "비교 방향(더·덜, 보다)이 뒤집힌 것을 놓친다"),
    "관계-주체": ("사실적 이해", 1, "누가·무엇이 했는지가 바뀐 것을 놓친다"),
    "관계-정도·범위": ("정확도(실수 관리)", 1, "정도·수량·범위(모든·일부·대부분·약)가 바뀐 것을 놓친다"),
    "관계-숫자": ("정확도(실수 관리)", 1, "숫자·단위·연도를 지문과 맞춰 보지 않는다"),
    "관계-수량 관계": ("추론·비판", 1, "한 값이 변할 때 다른 값이 느는지 주는지(비례·반비례)를 따라가지 못한다"),
    "관계-예외": ("추론·비판", 1, "원칙·예외·예외의 예외 가운데 어느 경우의 내용인지 놓친다"),
    "관계-중간 단계": ("사실적 이해", 1, "여러 단계로 이어진 과정에서 중간 단계나 그 단계에 작용하는 것을 건너뛰거나 섞는다"),
    "관계-요소·기능": ("사실적 이해", 1, "장치의 구성 요소나 작품의 기법이 각각 맡은 기능·효과를 서로 바꿔 짝짓는다"),
    "관계-부분 일치": ("정확도(실수 관리)", 1, "앞부분만 맞고 뒷부분이 틀린 선지를 맞다고 본다"),
    "추론-없는 내용": ("추론·비판", 1, "지문에 없는 내용이 덧붙은 것을 걸러내지 못한다"),
    "추론-비유": ("추론·비판", 1, "비유 표현을 실제 사실로 받아들인다"),
    "추론-문단 통합": ("추론·비판", 1, "여러 문단의 정보를 이어서 생각하지 못한다"),
    "추론-보기 적용": ("추론·비판", 1, "<보기>나 새 사례에 지문 내용을 적용하지 못한다"),
    "추론-관점 구분": ("추론·비판", 1, "글쓴이의 생각과 인용된 다른 사람의 생각을 섞는다"),
    "추론-글 구조": ("사실적 이해", 1, "글의 전개 방식과 문단 사이의 관계(통념-반박, 문제-해결, 비교)를 잘못 짚는다"),
    "추론-입장 분류": ("추론·비판", 1, "여러 사람·이론의 주장을 기준에 따라 나누지 못하고 서로 섞는다"),
    "추론-핵심 정보": ("사실적 이해", 1, "글의 중심 내용과 덧붙인 설명·예시를 가르지 못한다"),
    "추론-전제·결론": ("추론·비판", 1, "주장의 전제와 결론을 가르지 못하거나 숨은 전제를 찾지 못한다"),
    "문학-시어·화자": ("문학 감상", 1, "시어의 뜻이나 화자·인물의 상황과 마음을 잘못 읽는다"),
    "문학-표현법": ("문학 감상", 1, "직유·은유·반어 같은 표현법을 구분하지 못한다"),
    "문학-정서·태도 어휘": ("어휘력", 1, "'관조적·체념적·예찬적' 같은 정서·태도 어휘의 뜻을 모른다"),
    "문학-서술자·시점": ("문학 감상", 1, "서술자의 위치·시점과 서술 방식을 잘못 짚는다"),
    "문학-인물·갈등": ("문학 감상", 1, "인물 관계와 갈등의 원인·전개를 잘못 읽는다"),
    "문학-구성·장면": ("사실적 이해", 1, "장면 전환·시간 역전·액자 구성을 놓친다"),
    "문학-작품 비교": ("추론·비판", 1, "(가)(나) 작품의 공통점과 차이를 섞는다"),
    "문학-외적 준거": ("추론·비판", 1, "<보기>의 관점(작가·시대·이론)을 작품에 적용하지 못한다"),
    "문학-고전 어휘·문체": ("어휘력", 1, "고어·한자어와 옛 문체, 생략된 주어 때문에 고전 작품의 내용과 인물을 따라가지 못한다"),
    "문법-개념": ("문법(언어와 매체)", 1, "문법 개념(품사·문장 성분·안은문장 종류)을 헷갈린다"),
    "과정-발문": ("정확도(실수 관리)", 0.35, "'적절하지 않은 것'을 '적절한 것'으로 거꾸로 읽는다"),
    "과정-선지 끝까지": ("정확도(실수 관리)", 0.5, "선지를 끝까지 읽지 않고 고른다"),
    "과정-지문 재확인": ("정확도(실수 관리)", 0.5, "지문으로 돌아가 확인하지 않고 기억으로 푼다"),
    "과정-시간·집중": ("시간 관리", 0.6, "뒤쪽 문항에서 시간이 모자라거나 집중이 끊긴다"),
    "과정-단순 실수": ("정확도(실수 관리)", 0.15, "알고도 잘못 표시하거나 검토하다 고쳐서 틀린다"),
}
DEFAULT = {"문장-사실 대조": 1}  # 요인을 안 적은 문항
MAX_MISS = 0.97  # 한 요인을 놓칠 확률의 상한: 최하위도 가끔은 알아챈다
# 응시 태도 때문에 생긴 결과의 '원인' 이름과 설명
ATTITUDE_CAUSES = {"응시-포기": "시험 중간에 포기하고 남은 문항을 비웠다",
                   "응시-줄세우기": "문제를 읽지 않고 정해 둔 번호로 줄을 세워 찍었다"}
# 풀이 과정 요인의 모드별 자동 가중치. 시간·집중은 시험 모드에서만 문항 위치에 따라 붙는다.
AUTO = {"시험": {"과정-단순 실수": 1, "과정-지문 재확인": 0.5},
        "숙제": {"과정-단순 실수": 0.5, "과정-지문 재확인": 0.3}}


def cause_text(cause):
    return FACTORS[cause][2] if cause in FACTORS else ATTITUDE_CAUSES.get(cause, "-")


def context(i, n, mode):
    """문항 위치 → 진행 정도(frac)와 시간 압박(pos). 문항이 많을수록 뒤쪽 시간 압박이 커진다(30문항 이상이면 끝에서 1)."""
    frac = i / (n - 1) if n > 1 else 0
    pos = frac * min(1, n / 30) if mode == "시험" and n >= 5 else 0
    return {"frac": frac, "pos": pos, "mode": mode}


def needs(st, q, ctx):
    """문항이 요구하는 요인 → 가중치. 풀이 과정 요인은 자동으로 붙고, 문항에 적으면 그 값이 이긴다."""
    w = dict(AUTO[ctx["mode"]])
    if ctx["pos"] > 0:
        w["과정-시간·집중"] = ctx["pos"]
    if q["유형"] == "mc":
        w["과정-선지 끝까지"] = 1
    if q.get("부정발문"):
        w["과정-발문"] = 1
    w.update(q.get("요인") or DEFAULT)
    if ctx["pos"] > 0:  # 시간에 쫓기면 문장을 덜 꼼꼼히 읽는다: 독해 속도가 느릴수록 문장 요인을 더 놓친다(최대 2배)
        rush = 1 + ctx["pos"] * (100 - st["능력치"]["독해 속도"]) / 100
        w = {f: v * rush if f.startswith("문장-") else v for f, v in w.items()}
    return w


def guess(st, q):
    """못 풀었을 때 찍어서 맞힐 확률."""
    g = st["찍기"]
    if q["유형"] == "ox":  # 모르면 O를 고르는 버릇 → 정답이 X인 함정 문항에서 더 틀린다
        return g["모를 때 O 고를 확률"] if q["정답"] == "O" else 1 - g["모를 때 O 고를 확률"]
    if q["유형"] == "mc":
        return min(0.5, 1 / max(2, q.get("선지수", 5) - g["지울 수 있는 오답 수"]))
    return q.get("찍기", 0.05)


def override(st, q, ctx):
    """응시 태도가 이 문항의 답을 정해 버리면 (원인, 답)을, 아니면 None을 돌려준다. 답 None은 빈칸."""
    t = st.get("응시 태도") or {}
    if t.get("유형") == "포기" and ctx["frac"] >= t["포기 지점"]:
        return "응시-포기", None
    if t.get("유형") == "줄세우기" and ctx["frac"] >= t["줄세우기 시작"]:
        if q["유형"] == "mc":
            return "응시-줄세우기", min(t["줄세우기 번호"], q.get("선지수", 5))
        return "응시-줄세우기", t["줄세우기 OX"] if q["유형"] == "ox" else None
    return None


def blank_rate(st):
    t = st.get("응시 태도") or {}
    return t.get("빈칸 확률", 0) if t.get("유형") == "빈칸" else 0


def miss(st, f, w):
    return min(MAX_MISS, st["오류 확률"][f] * w)


def p_correct(st, q, ctx):
    if forced := override(st, q, ctx):
        return float(forced[1] is not None and forced[1] == q["정답"])
    solve = 1
    for f, w in needs(st, q, ctx).items():
        solve *= 1 - miss(st, f, w)
    return solve + (1 - solve) * guess(st, q) * (1 - blank_rate(st))


def pick_wrong(q, failed, rng):
    """틀린 답 고르기. 5지선다에서 '선지 요인'이 적힌 오답은, 학생이 놓친 요인과 겹칠수록 더 자주 고른다."""
    if q["유형"] == "ox":
        return "X" if q["정답"] == "O" else "O"
    if q["유형"] != "mc":
        return "(오답)"
    lures = q.get("선지 요인") or {}
    wrong = [n for n in range(1, q.get("선지수", 5) + 1) if n != q["정답"]]
    weights = [1 + 3 * len(set(lures.get(str(n), [])) & set(failed)) for n in wrong]
    return rng.choices(wrong, weights)[0]


def roll(st, q, ctx, rng):
    """주사위로 한 문항의 결과를 정한다 → (결과, 고른 답, 원인, 놓친 요인).
    결과는 맞음 / 운으로 맞음 / 틀림 / 빈칸."""
    if forced := override(st, q, ctx):
        cause, ans = forced
        if ans is None:
            return "빈칸", None, cause, []
        return ("운으로 맞음" if ans == q["정답"] else "틀림"), ans, cause, []
    probs = {f: miss(st, f, w) for f, w in needs(st, q, ctx).items()}
    failed = [f for f, p in probs.items() if rng.random() < p]
    if not failed:
        return "맞음", q["정답"], None, []
    cause = max(failed, key=probs.get)
    if rng.random() < blank_rate(st):
        return "빈칸", None, cause, failed
    if rng.random() < guess(st, q):
        return "운으로 맞음", q["정답"], cause, failed
    return "틀림", pick_wrong(q, failed, rng), cause, failed


def _standard_test():
    """기준 시험: 수능 국어 구성(독서 17 · 문학 17 · 선택 11, 5지선다 45문항)을 흉내 낸 가상 시험.
    학생의 '예상 원점수'에 놓칠 확률 크기를 맞추는 데 쓴다. 정답 번호는 1~5를 고르게 돌린다."""
    rng = random.Random(0)
    read = [f for f in FACTORS if f.split("-")[0] in ("어휘", "문장", "관계", "추론")]
    lit = [f for f in FACTORS if f.startswith("문학-")]
    sentence = [f for f in FACTORS if f.startswith("문장-")]
    test = []
    for i in range(45):
        if i < 17 or i >= 39:  # 독서 17문항, 선택과목 중 화작·매체 6문항
            fs = rng.sample(read, 2)
        elif i < 34:  # 문학 17문항: 문학 요인 하나 + 문학 요인이나 감상에 쓰이는 독해 요인 하나
            fs = rng.sample(lit, 1) + rng.sample([f for f in lit + ["추론-보기 적용", "어휘-유의 표현", "추론-비유"]], 1)
        else:  # 선택과목 중 문법 5문항
            fs = ["문법-개념", rng.choice(sentence)]
        test.append({"id": f"기준{i + 1}", "유형": "mc", "정답": i % 5 + 1, "선지수": 5,
                     "부정발문": rng.random() < 0.4, "요인": dict.fromkeys(fs, 1)})
    return test


STANDARD = _standard_test()
STANDARD_CTX = [context(i, len(STANDARD), "시험") for i in range(len(STANDARD))]


def standard_score(st):
    return mean(p_correct(st, q, c) for q, c in zip(STANDARD, STANDARD_CTX))


def scaled(questions, s):
    """시험 난이도 배율: 문항에 적은 요인 가중치에 s를 곱한다(풀이 과정 요인은 그대로). 1보다 크면 어렵게, 작으면 쉽게."""
    if s == 1:
        return questions
    return [{**q, "요인": {f: w * s for f, w in (q.get("요인") or DEFAULT).items()}} for q in questions]


def expected_score(st, questions, mode="시험"):
    """100점 만점 기대 점수. 문항에 '배점'이 있으면 배점대로, 없으면 문항마다 같게 센다."""
    n, pts = len(questions), [q.get("배점", 1) for q in questions]
    return 100 * sum(p_correct(st, q, context(i, n, mode)) * w for i, (q, w) in enumerate(zip(questions, pts))) / sum(pts)


def band_centers(cuts):
    """수능 9등급의 1~8등급 원점수 컷(높은 등급부터) → 1~9등급 점수 구간의 가운데."""
    bounds = [101, *cuts, 0]
    return [(bounds[g + 1] + bounds[g] - 1) / 2 for g in range(9)]


def load_cuts(arg):
    """'2025화작'처럼 data/수능_등급컷.json에 있는 이름, 또는 '95,88,79,69,58,45,33,23'처럼 1~8등급 원점수 8개."""
    presets = {k: v for k, v in json.loads(CUTS_FILE.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    try:
        cuts = presets[arg] if arg in presets else [float(x) for x in arg.split(",")]
    except ValueError:
        cuts = []
    if not (len(cuts) == 8 and all(0 < c <= 100 for c in cuts) and all(a > b for a, b in zip(cuts, cuts[1:]))):
        sys.exit(f"등급컷은 {', '.join(presets)} 중 하나이거나, 1등급부터 8등급까지 원점수 8개를 높은 점수부터 쉼표로 이어 써야 해요.")
    return cuts


def fit_difficulty(questions, students, cuts, mode="시험"):
    """시험 난이도 맞추기(equating): 같은 등급 학생들의 평균 기대 점수가 실제 등급컷 구간의 가운데에 오도록 난이도 배율 s를 찾는다.
    9등급은 응시 태도가 섞이고 구간 아래가 열려 있어 빼고, 1~8등급으로 맞춘다.
    돌려주는 값: (s, {등급: (구간 가운데, 배율 1일 때 평균, 맞춘 뒤 평균)})"""
    if any(st["성적"].get("등급제") != "수능9" for st in students):
        sys.exit("난이도 맞추기는 수능 9등급제 학생으로만 할 수 있어요(config.json의 등급제).")
    centers, groups = band_centers(cuts), {}
    for st in students:
        if st["성적"]["등급"] <= 8:
            groups.setdefault(st["성적"]["등급"], []).append(st)

    def means(s):
        qs = scaled(questions, s)
        return {g: mean(expected_score(st, qs, mode) for st in grp) for g, grp in sorted(groups.items())}

    gap = lambda s: mean(m - centers[g - 1] for g, m in means(s).items())  # s가 커질수록 점수가 내려가 작아진다
    lo, hi = 0.05, 5.0
    gap_lo, gap_hi = gap(lo), gap(hi)
    if gap_lo < 0 or gap_hi > 0:
        s = lo if gap_lo < 0 else hi
        print(f"주의: 배율 {lo}~{hi} 안에서는 등급컷에 맞출 수 없어 {s}로 둡니다.")
    else:
        for _ in range(30):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if gap(mid) > 0 else (lo, mid)
        s = round((lo + hi) / 2, 3)
    before, after = means(1), means(s)
    return s, {g: (centers[g - 1], before[g], after[g]) for g in groups}


def run(questions, students, 회차=1, mode="시험"):
    n, out = len(questions), {}
    for st in students:
        rows = []
        for i, q in enumerate(questions):
            ctx = context(i, n, mode)
            rng = random.Random(f"{회차}|{st['id']}|{q['id']}")
            result, answer, cause, failed = roll(st, q, ctx, rng)
            rows.append({"id": q["id"], "맞힐 확률": round(p_correct(st, q, ctx), 3), "결과": result,
                         "고른 답": answer, "정답": q["정답"], "원인": cause, "놓친 요인": failed})
        pts = [q.get("배점", 1) for q in questions]
        out[st["id"]] = {"기대 정답률": round(mean(r["맞힐 확률"] for r in rows), 3),
                         "굴린 정답률": round(mean(r["결과"] in ("맞음", "운으로 맞음") for r in rows), 3),
                         "기대 점수": round(100 * sum(r["맞힐 확률"] * w for r, w in zip(rows, pts)) / sum(pts), 1),
                         "굴린 점수": round(100 * sum(w for r, w in zip(rows, pts) if r["결과"] in ("맞음", "운으로 맞음")) / sum(pts), 1),
                         "문항": rows}
    return out


def report(questions, students, res, mode):
    few = len(students) <= 12
    levels = sorted({s["성적"]["레벨"] for s in students})
    by_level = lambda l: [s["id"] for s in students if s["성적"]["레벨"] == l]
    head = [s["id"] for s in students] if few else [f"L{l}" for l in levels]
    groups = [[s["id"]] for s in students] if few else [by_level(l) for l in levels]
    print(f"## 문항별 맞힐 확률(%) · {mode} 모드\n")
    print("| 문항 | 정답 | 요인 | " + " | ".join(head) + " |\n|---|---|---|" + "---:|" * len(head))
    for i, q in enumerate(questions):
        cells = [f"{mean(res[sid]['문항'][i]['맞힐 확률'] for sid in g) * 100:.0f}" for g in groups]
        print(f"| {q['id']} | {q['정답']} | {', '.join(q.get('요인') or DEFAULT)} | " + " | ".join(cells) + " |")
    print("| **평균** | | | " + " | ".join(f"**{mean(res[sid]['기대 정답률'] for sid in g) * 100:.0f}**" for g in groups) + " |")
    if few:
        print("\n## 학생별 결과 (확률대로 주사위를 굴려 정함)\n")
        for s in students:
            r = res[s["id"]]
            pick = lambda kind: [x for x in r["문항"] if x["결과"] == kind]
            wrong = [f"{x['id']}→{x['고른 답']}({x['원인']})" for x in pick("틀림")]
            blank = [f"{x['id']}({x['원인']})" for x in pick("빈칸")]
            att = s.get("응시 태도", {}).get("유형", "성실")
            print(f"- **{s['id']} {s['기본정보']['이름']}** (레벨 {s['성적']['레벨']}, 응시 태도 {att}): "
                  f"기대 {r['기대 정답률'] * 100:.0f}% · 굴린 결과 {r['굴린 정답률'] * 100:.0f}%"
                  + (f" · 100점 환산 기대 {r['기대 점수']:.0f}점, 굴린 {r['굴린 점수']:.0f}점\n" if any("배점" in q for q in questions) else "\n") +
                  f"  - 틀림: {', '.join(wrong) or '없음'}\n"
                  f"  - 빈칸: {', '.join(blank) or '없음'}\n"
                  f"  - 운으로 맞음: {', '.join(x['id'] for x in pick('운으로 맞음')) or '없음'}")


def question_problems(q):
    """문항 하나의 형식 문제를 사람이 읽을 말로 돌려준다(없으면 빈 목록)."""
    out = []
    if not q.get("id"):
        out.append("id가 없어요")
    kind, ans = q.get("유형"), q.get("정답")
    if kind not in ("ox", "mc", "기타"):
        out.append(f"유형은 ox / mc / 기타 중 하나여야 해요 (지금: {kind!r})")
    if kind == "ox" and ans not in ("O", "X"):
        out.append(f"ox 문항의 정답은 \"O\" 또는 \"X\"여야 해요 (지금: {ans!r})")
    n = q.get("선지수", 5)
    if kind == "mc":
        if not (isinstance(n, int) and n >= 2):
            out.append("선지수는 2 이상의 정수여야 해요")
        elif not (isinstance(ans, int) and 1 <= ans <= n):
            out.append(f"mc 문항의 정답은 1~{n} 사이 선지 번호여야 해요 (지금: {ans!r})")
    if kind == "기타" and "정답" not in q:
        out.append("정답이 없어요")
    if "배점" in q and not (isinstance(q["배점"], (int, float)) and not isinstance(q["배점"], bool) and q["배점"] > 0):
        out.append(f"배점은 0보다 큰 숫자여야 해요 (지금: {q['배점']!r})")
    factors = q.get("요인") or {}
    if unknown := [f for f in factors if f not in FACTORS]:
        out.append(f"모르는 요인 {unknown} (이름은 --요인 으로 확인)")
    if any(not isinstance(w, (int, float)) or not 0 < w <= 3 for w in factors.values()):
        out.append("요인 가중치는 0보다 크고 3 이하인 숫자여야 해요")
    lures = q.get("선지 요인")
    if lures is not None:
        if kind != "mc" or not isinstance(lures, dict):
            out.append("선지 요인은 mc 문항에만, {\"선지 번호\": [요인, ...]} 꼴로 써요")
        else:
            for key, fs in lures.items():
                if not (str(key).isdigit() and 1 <= int(key) <= n and int(key) != ans):
                    out.append(f"선지 요인의 번호 {key!r}는 정답이 아닌 1~{n} 사이 번호여야 해요")
                if not isinstance(fs, list) or [f for f in fs if f not in FACTORS]:
                    out.append(f"선지 요인 {key}번의 요인 목록이 잘못됐어요 (이름은 --요인 으로 확인)")
    return out


def load_questions(path):
    try:
        qs = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"문항 파일을 읽지 못했어요: {e}")
    if not isinstance(qs, list) or not qs:
        sys.exit("문항 파일은 문항 객체들의 목록([...])이어야 해요.")
    errors = []
    for i, q in enumerate(qs, 1):
        if isinstance(q.get("요인"), list):
            q["요인"] = dict.fromkeys(q["요인"], 1)
        errors += [f"{q.get('id') or f'{i}번째 문항'}: {msg}" for msg in question_problems(q)]
    if len({q.get("id") for q in qs}) != len(qs):
        errors.append("문항 id가 겹쳐요")
    if errors:
        sys.exit("문항 형식 오류:\n- " + "\n- ".join(errors))
    return qs


def load_students():
    return [json.loads(line) for line in STUDENTS.open(encoding="utf-8")]


def self_check():
    students = load_students()
    # 1) 확률 공식과 주사위가 같은 값을 내는가 (성실·빈칸·포기·줄세우기 학생 모두)
    qs = [{"id": "t1", "유형": "ox", "정답": "X", "요인": {"문장-조사": 1, "문장-안긴문장": 0.5}},
          {"id": "t2", "유형": "mc", "정답": 3, "선지수": 5, "부정발문": True, "요인": {"관계-인과": 1}}]
    picked = {}
    for s in students:
        picked.setdefault(s.get("응시 태도", {}).get("유형", "성실"), s)
    for st in list(picked.values()) + students[7::45]:
        for q in qs:
            for ctx in (context(3, 10, "시험"), context(9, 10, "숙제")):
                rng = random.Random(1)
                freq = mean(roll(st, q, ctx, rng)[0] in ("맞음", "운으로 맞음") for _ in range(20000))
                assert abs(freq - p_correct(st, q, ctx)) < 0.015, (st["id"], q["id"], freq, p_correct(st, q, ctx))
    # 2) 기준 시험 기대 점수가 레벨을 따라 오르고, 예상 원점수와 맞는가
    levels = sorted({s["성적"]["레벨"] for s in students})
    by = lambda fn: [mean(fn(s) for s in students if s["성적"]["레벨"] == l) for l in levels]
    std, raw = by(lambda s: standard_score(s) * 100), by(lambda s: s["성적"]["예상 원점수"])
    assert all(a < b for a, b in zip(std, std[1:])), std
    assert all(abs(a - b) < 4 for a, b in zip(std, raw)), (std, raw)
    # 3) 시험 뒤쪽에서는 읽기가 느린 학생의 문장 요인 가중치가 숙제보다 크고, 다른 요인은 그대로인가
    slow = min(students, key=lambda s: s["능력치"]["독해 속도"])
    late, home = needs(slow, qs[0], context(29, 30, "시험")), needs(slow, qs[0], context(29, 30, "숙제"))
    assert late["문장-조사"] > home["문장-조사"] and needs(slow, qs[1], context(29, 30, "시험"))["관계-인과"] == 1, (late, home)
    # 4) 요인 설명서가 코드의 요인 목록과 어긋나지 않는가
    missing = [f for f in FACTORS if f"`{f}`" not in FACTOR_DOC.read_text(encoding="utf-8")]
    assert not missing, f"references/factors.md 에 없는 요인: {missing}"
    # 5) 난이도 맞추기: 학생 기준을 만든 기준 시험을 5개년 평균 등급컷에 맞추면 배율이 1 근처이고, 맞춘 뒤 평균 차가 없는가
    s, table = fit_difficulty(STANDARD, students, load_cuts("5개년평균"))
    assert 0.8 <= s <= 1.25, s
    assert abs(mean(after - center for center, _, after in table.values())) < 0.5, table
    assert scaled(STANDARD, 1.5)[0]["요인"] != STANDARD[0]["요인"] and scaled(STANDARD, 1) is STANDARD
    print("점검 통과\n기준 시험 기대 점수(레벨 낮은→높은):", [round(x) for x in std],
          "\n예상 원점수 평균                :", [round(x) for x in raw],
          f"\n기준 시험을 5개년 평균 등급컷에 맞춘 난이도 배율: {s}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("문항", nargs="?")
    p.add_argument("--학생"), p.add_argument("--레벨"), p.add_argument("--전체", action="store_true")
    p.add_argument("--모드", choices=["시험", "숙제"], default="시험")
    p.add_argument("--회차", type=int, default=1), p.add_argument("--저장")
    p.add_argument("--난이도", type=float, default=1.0), p.add_argument("--등급컷")
    p.add_argument("--요인", action="store_true"), p.add_argument("--점검", action="store_true")
    a = p.parse_args()
    if a.난이도 <= 0:
        sys.exit("난이도 배율은 0보다 커야 해요.")
    if a.등급컷 and a.난이도 != 1:
        sys.exit("--난이도와 --등급컷은 함께 쓸 수 없어요. --등급컷을 주면 배율을 자동으로 찾아요.")
    if a.요인:
        return print("\n".join(f"{f}: {d}" for f, (_, _, d) in FACTORS.items()))
    if a.점검:
        return self_check()
    if not a.문항:
        sys.exit(__doc__)
    questions = load_questions(a.문항)
    everyone = load_students()
    students = {s["id"]: s for s in everyone}
    if a.전체:
        ids = list(students)
    elif a.학생:
        ids = a.학생.split(",")
    else:
        first = {}  # 레벨마다 첫 번째 학생
        for s in everyone:
            first.setdefault(s["성적"]["레벨"], s["id"])
        top = max(first)
        wanted = [int(l) for l in a.레벨.split(",")] if a.레벨 else sorted({round(1 + (top - 1) * x) for x in (0.12, 0.45, 0.82)})  # 9레벨·10레벨 모두 2·5·8
        if bad := [l for l in wanted if l not in first]:
            sys.exit(f"없는 레벨: {bad} (1~{top})")
        ids = [first[l] for l in wanted]
    if missing := [i for i in ids if i not in students]:
        sys.exit(f"없는 학생: {missing}")
    chosen = [students[i] for i in ids]
    s = a.난이도
    if a.등급컷:  # 실제 등급컷이 있는 시험이면 학생 전체로 난이도 배율을 맞춘다
        s, table = fit_difficulty(questions, everyone, load_cuts(a.등급컷), a.모드)
        print(f"## 시험 난이도 맞추기 (등급컷 {a.등급컷}) → 배율 {s}\n")
        print("| 등급 | 실제 구간 가운데 | 배율 1일 때 평균 | 맞춘 뒤 평균 |\n|---|---:|---:|---:|")
        for g, (center, before, after) in sorted(table.items()):
            print(f"| {g} | {center:.1f} | {before:.1f} | {after:.1f} |")
        print()
    elif s != 1:
        print(f"시험 난이도 배율 {s}: 문항에 적은 요인 가중치에 {s}를 곱해 계산합니다.\n")
    questions = scaled(questions, s)
    res = run(questions, chosen, a.회차, a.모드)
    report(questions, chosen, res, a.모드)
    if a.저장:
        Path(a.저장).write_text(json.dumps({"회차": a.회차, "모드": a.모드, "난이도": s, "학생": res}, ensure_ascii=False, indent=1),
                               encoding="utf-8")
        print(f"\n저장: {a.저장}")


if __name__ == "__main__":
    main()
