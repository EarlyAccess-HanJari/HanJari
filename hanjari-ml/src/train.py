"""모델·피처 비교 실험.

평가: 시간순 전진 검증. 날짜가 MIN_DAYS 이상이면 날짜 블록, 아니면 운행(시작 시각순) 블록 FOLDS+2 개로 나눠
      블록 i(2..) 를 그 앞 블록 전부로 학습해 예측 → 지표 평균. 하루짜리는 "점검용".
점 예측(도착 재차 y): persistence / 규칙(지금 재차 + 남은 구간 CSV 평균 순승차) / 부스팅(규칙 잔차 학습).
  - 운행 1회당 가중치 합 1. 바로 앞(k=0)은 숫자 = 지금 재차, 확률 = (정류장, 정차 여부) 조건 실제 변화 분포.
확률 P(탑승) = P(y − 하차 ≤ C − N − 1), N = 0..40 → Brier, '여유'(P≥0.9)·'어려움'(P≤0.3) 표시별 API 기준 계산 탑승률.
  - 규칙: 학습셋 잔차 경험분포. XGB: 다분위수(5~95%) 보간.
피처 묶음을 하나씩 더해 효과(ablation)를 본다.
'여유' 기준은 (시간대 × 거리) 칸별로 API 기준 계산 탑승 ≥ 목표(평소 97%, 수업 직전 피크 99.5%)를 지키는 가장 낮은 P 를 데이터로 고른다
  (너무 세면 늘 '어려움'만 뜸). 피크 = 버스 도착 후 10~35분 안에 강좌 25개 이상 시작, 또는 11시 전 도착이면 0~35분 안 16개 이상
  (대면+BL. 10-05 전엔 대면만·20개. 11-25 오전 기준 추가, 11-26 낮 40 → 25).
수업 시작 정각(09:00·10:30·12:00·13:30·15:00 …) 직전 몰림: 버스가 정류장에 온 뒤 타고 가서 걷는 시간이 있으므로
  "도착 후 10~35분 사이에 시작하는 강좌 수"(class_board_win)와 다음 큰 수업까지 남은 분(min_to_class)으로 잡는다.
실행: env -u PYTHONPATH /data/VI001/vi004/workspace/miniconda3/envs/dacon/bin/python src/train.py
"""
import os
from functools import lru_cache
import numpy as np
import pandas as pd
from pathlib import Path
import xgboost as xgb
import data_quality as DQ
from build_dataset import REFLECT_SEC
from feature_schema import GROUPS

P = Path(__file__).resolve().parents[1] / "data/processed"
DATASET = P / "dataset.csv"  # sweep.py 가 고정 스냅샷으로 바꿔 씀
MIN_DAYS, FOLDS = 5, 4
CAPACITY = {  # (노선, busType) → 실제 만차 인원(API 기준, 11-04 src/exp_practical_capacity.py). busType 은 일반/저상 구분일 뿐
    # 법정 정원(카운티 마을버스형 승객 20~22)보다 훨씬 끼어 탄다. 혼잡 시간 붐비는 정류장을 떠날 때 인원 상위 1%·더 못 타는 인원으로 정함.
    # 차량별 값은 config/boarding_policy.json 이 우선. 관측 최대로 올리지 않는다(그 방식이 종로03 71명·98% 오표시를 만들었다).
    ("sb02", "0"): 35, ("sb02", "1"): 50,  # 11-17 38·60 → 35·50 (docs/PRACTICAL_CAPACITY_20261117.md)
    ("jr03", "0"): 52, ("jr03", "1"): 54,
}


def cap(route, bt):
    # API 관측 최대는 실제 정원의 근거가 아니므로 사용하지 않는다.
    return CAPACITY.get((route, bt), 33)


def capacity_policy():
    """확률 검증에 쓴 판단 기준. 정원표나 예측 후처리가 바뀌면 이전 검증을 재사용하지 않는다."""
    return {"version": "verified-vehicles-unclipped-v2", "source_schema": DQ.SCHEMA_VERSION, "fallback": 33,
            "calibration": "practical-capacity-surge-v1",
            "values": [[r, b, c] for (r, b), c in sorted(CAPACITY.items())],
            "vehicles": sorted([[v["route"], v["plate"], v["vehicle_id"], v["capacity"]]
                                for v in DQ.boarding_policy()["vehicles"]])}


def row_capacities(d):
    """현장 확인 정원 우선. 미확인 차량의 잠정값은 오프라인 API 대리지표에만 쓴다."""
    verified = verified_capacities(d)
    return np.where(np.isfinite(verified), verified, [cap(r, b) for r, b in zip(d["route"], d["bus_type"])])


def verified_capacities(d):
    # 필요한 세 열만 읽는다(11-04: itertuples 가 60열 전체로 행마다 튜플을 만들어 마감이 느리고 메모리를 썼다)
    registry = {(v["route"], v["plate"], v["vehicle_id"]): v["capacity"] for v in DQ.boarding_policy()["vehicles"]}
    ids = d["vehicle_id"].astype(str) if "vehicle_id" in d else [""] * len(d)
    return np.array([registry.get(k, np.nan) for k in zip(d["route"], d["plate"], ids)], dtype=float)


NS = np.arange(0, 41)
QS = np.round(np.linspace(0.05, 0.95, 9), 3)  # 10-01: 19개 → 9개(정확도 같고 학습 메모리·시간↓, 서버 한 대 1GB 용)
# 11-26: 위 꼬리 0.98·0.99 추가 — 1정류장+ P 가 0.975 에서 멈춰 수업 직전 '여유'를 더 조일 수 없었다(상한 → 0.995).
#   확률을 읽는 쪽은 모델 meta 의 qs 를 쓴다. 비용(12-02, #35 위, 코어 1개·n_jobs 2, 54일 흉내): 최대 RSS 1020→1039MiB,
#   학습 시간 +9%. 최대치는 분위수와 무관하게 이미 650M 을 넘는다(main 도 같음, PR #37 본문).
QS = np.round(np.append(QS, [0.98, 0.99]), 3)
# 스윕 100개(09-23)에서 일관되게 좋았던 설정: 얕은 트리·낮은 학습률·운행 가중·바로 앞 규칙 고정. 실험에서 바꿔 쓰도록 모듈 변수
# 09-30 깊이2→5 (평일 3폴드 MAE 3.25→2.95). 10-01 트리 600·lr 0.03 → 300·0.06 (평일 4폴드 2.844→2.839, 학습 메모리 609→472MB, src/exp_small.py)
XGB_KW = dict(n_estimators=300, max_depth=5, learning_rate=0.06, min_child_weight=5, subsample=0.8, random_state=0,
              n_jobs=min(8, os.cpu_count() or 1))  # 코어 수만큼(오라클 2) — 공유 서버는 8로 제한
PEAK_CLASSES = 40  # 버스 도착 후 10~35분 안에 이만큼 이상 강좌가 시작하면 '수업 직전' (10-05: BL 포함으로 수업 수 ~2배 → 20→40, 피크 칸 비율 8%→6.5%)
# 11-25: 위 기준만으로는 월·수·목 낮 수업 전만 '수업 직전'이었고 아침은 한 번도 안 걸렸다(9·10·10:30 수업은 16~34개).
#   아침은 모두 밖에서 오는 첫 수업이라 강좌 수가 적어도 붐빈다(성북02 9/23~11/13: 오전 창 16~35개 붐빔 9~27%, 낮 16~40개 0~5%),
#   녹십자 가장 붐비는 칸은 수업 10분 안쪽 도착(08:45~09:00 붐빔 58%)이다 → 오전 도착은 0~35분 안 강좌 PEAK_CLASSES_AM 개 이상이면 '수업 직전'.
#   16 = 평일 9시 수업이 가장 적은 월요일 강좌 수. 성북02 '수업 직전' 운행 5.5%→12.0%, 붐빈 운행 중 잡는 비율 40%→69%(prefix: 마지막 폴드 제외).
PEAK_CLASSES_AM, PEAK_AM_END = 16, 11 * 60
# 11-26: 40 → 25. 화요일(가장 많은 시각 37개)·금요일(27개)은 하루 종일 '수업 직전'이 0이었다(지용: "수업시간 앞에를 좀 더 타이트하게, 아직 99%가 안 되네").
#   두 기간(학습 끝 11/09·11/16 → 11/26까지) 수업 직전 '여유' 정확도: 지금(40, 목표 98%) 98.1·98.2% →
#   25 + 위 꼬리 분위수 + 목표 99.5% 99.5·99.5%(거리별 모두 99.3%+), 수업 직전 '여유' 비율 45%. 평소 99.1% 그대로.
#   12-02 오전 기준(16)과 같이 켜고 다시(→11/25 채점): 40+오전16·98% 98.7·98.8% → 25+오전16·99.5% 99.6·99.7%(거리별 99.6%+),
#   수업 직전 '여유' 비율 57→48%, 평소 정확도 99.1·99.1 → 99.2·99.1%.
PEAK_CLASSES = 25


CAT_COLS = ["route", "stop", "bus_type", "weekday", "term", "exam", "holiday"]


def table_revision(path):
    stat = path.stat()
    return str(path.resolve()), stat.st_mtime_ns, stat.st_size


@lru_cache(maxsize=4)
def _read_table(path, mtime, size):
    return pd.read_csv(path, dtype=str)


def read_table(path):
    return _read_table(*table_revision(path)).copy(deep=True)


# 버스가 지나갈 정류장 앞 지하철역(정류장 순번 → 역 코드). 성북02 30·31 한성대입구, 종로03 19 동대문·20 동묘앞·23 창신
SUBWAY_STATIONS = {"sb02": {30: ["0419"], 31: ["0419"]}, "jr03": {19: ["0421", "0155"], 20: ["0159", "2637"], 23: ["2638"]}}


def subway_rush(d):
    """11-16: 버스가 아직 지날(지금 서 있거나 막 떠난 곳 포함, s 제외) 역 앞 정류장에 [지금−4분, 도착−1분] 사이 서는 열차 수를
    작동할 때만 켠다 — 종로03 17~20시(퇴근해 역에서 내린 주민), 성북02 은 30분 안 시작 강좌 수에 비례(수업 가는 학생).
    하루 내내 그대로 넣으면 효과가 없었다(09-30, 11-16 재확인). 조건부로 켜면 1정류장+ 앞 10명 '여유'인데 못 탐 74→66대·55→51대."""
    tab = read_table(P / "subway_trains.csv")
    trains = {k: np.sort(g["sec"].astype(float).values) for k, g in tab.groupby(["day", "station"])}
    t = pd.to_timedelta(d["time"]).dt.total_seconds().values
    eta = np.nan_to_num(pd.to_numeric(d["eta"], errors="coerce").values.astype(float))
    day = np.where(d["weekday"].values == "토", "SAT", "DAY")
    n = np.zeros(len(d))
    keys = pd.DataFrame({"r": d["route"].values, "s": d["stop"].astype(int).values, "k": d["stops_away"].astype(int).values, "day": day})
    for (r, s, k, dy), idx in keys.groupby(["r", "s", "k", "day"]).indices.items():
        codes = [c for j, cs in SUBWAY_STATIONS.get(r, {}).items() if s - k - 1 <= j <= s - 1 for c in cs]
        if codes:
            x = np.sort(np.concatenate([trains[(dy, c)] for c in codes]))
            n[idx] = np.maximum(np.searchsorted(x, t[idx] + eta[idx] - 60, side="right") - np.searchsorted(x, t[idx] - 240, side="left"), 0)
    h = d["minute"].values / 60
    eve = np.where((d["route"].values == "jr03") & (h >= 17) & (h < 20), n, 0.0)
    cls = np.where(d["route"].values == "sb02", n * np.minimum(d["class_next30"].values, 60) / 60, 0.0)
    return eve, cls


TEXT_COLS = {"date", "time", "route", "stop", "plate", "data_status", "vehicle_id", "source_updated", "bus_type", "arrive_time"}


def read_rows(path, skip=()):
    """학습 CSV(dataset.csv·하루 캐시)를 숫자는 32비트로 읽는다. XGBoost 는 어차피 float32 로 계산해 모델은 같다.
    11-18: 64비트로 읽으면 표 217MB·읽는 순간 615MB(1GB 서버에서 매일 학습이 스왑을 씀) → 152MB·462MB."""
    cols = [c for c in pd.read_csv(path, nrows=0).columns if c not in skip]
    return pd.read_csv(path, usecols=cols, dtype={c: (str if c in TEXT_COLS else np.int64 if c == "source_schema" else np.float32)
                                                  for c in cols})


def release_memory():
    """버린 큰 표의 메모리를 운영체제에 돌려준다(파이썬·glibc 는 해제해도 바로 돌려주지 않아 1GB 서버에서 스왑을 썼다).
    pandas 3 의 글자 열은 pyarrow 메모리 풀(mimalloc)에 있고, 이 풀은 따로 비워야 한다(11-18: 학습 직전 513MB → 356MB)."""
    import ctypes
    import gc
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass
    try:
        import pyarrow
        pyarrow.default_memory_pool().release_unused()
    except (ImportError, AttributeError):
        pass


def features(d=None, cats=None, skip=()):
    """d: build_dataset 행(없으면 dataset.csv). cats: 범주 → 코드 표(서비스는 학습 때 표를 그대로 써야 코드가 같음).
    skip: dataset.csv 에서 읽지 않을 열(학습에 안 쓰는 이력·기록 열)."""
    training = d is None
    if training:
        d = read_rows(DATASET, skip)
    if "source_schema" not in d or not (d.source_schema == DQ.SCHEMA_VERSION).all():
        raise ValueError("이전 검증 규칙의 데이터셋: 원본 로그에서 build_dataset.py 재빌드 필요")
    if "data_status" not in d or not d.data_status.eq("ok").all() or d.r_now.isna().any():
        raise ValueError("검증되지 않은 인원 입력은 학습/예측할 수 없음")
    if not (np.isfinite(d.r_now) & (d.r_now >= 0) & (d.r_now % 1 == 0)).all():
        raise ValueError("인원은 0 이상의 유한 정수여야 함")
    if training and ("y" not in d or d.y.isna().any()):
        raise ValueError("학습 정답이 비어 있음")
    if "y" in d and d.y.notna().any() and not (np.isfinite(d.y) & (d.y >= 0) & (d.y % 1 == 0)).all():
        raise ValueError("잘못된 학습 정답")
    d = d.astype({"date": str, "stop": str, "bus_type": str})
    cal = read_table(P / "calendar.csv").set_index("date")
    # 11-04: merge 는 42만 행 표 전체를 한 번 더 복사해 마감 메모리 최대치였다 → 날짜로 열만 붙인다(값·순서 동일)
    d = d.reset_index(drop=True)
    for c in ("weekday", "term", "exam", "holiday"):
        d[c] = d["date"].map(cal[c])
    d["holiday"] = d["holiday"].notna() & (d["holiday"] != "")
    d["exam"] = d["exam"].fillna("")
    d["minute"] = d["time"].str.slice(0, 2).astype(int) * 60 + d["time"].str.slice(3, 5).astype(int)
    # ponytail: 모든 날짜에 2026-2 시간표 적용. 다른 학기 데이터가 섞이면 yearhakgi 로 맞출 것.
    cs = read_table(P / "class_starts.csv")
    cs["m"] = cs["start"].str[:2].astype(int) * 60 + cs["start"].str[3:].astype(int)
    cs["n"] = cs["n"].astype(int)
    arrive = (d["minute"] + d["eta"] / 60).values
    # 요일별로 시작 시각순 정렬 + 누적 강좌 수 → [a+lo, a+hi) 강좌 수 = 누적[첫 m ≥ a+hi] − 누적[첫 m ≥ a+lo].
    #   (10-18: 행마다 시간표를 거르던 반복이 하루 마감에서 features() 한 번에 ~30분, 두 번 불려 ~60분 → 몇 초. 값은 같음)
    def win(lo, hi):
        out = np.zeros(len(d), dtype=np.int64)
        for wd, g in cs.sort_values("m", kind="stable").groupby("weekday"):
            at, cum = (d["weekday"] == wd).values, np.r_[0, g.n.cumsum().values]
            out[at] = cum[np.searchsorted(g.m.values, arrive[at] + hi)] - cum[np.searchsorted(g.m.values, arrive[at] + lo)]
        return out
    d["class_board_win"] = win(10, 35)
    for w in (30, 60):
        d[f"class_next{w}"] = win(0, w)
    big = cs[cs.n >= 5].sort_values("m", kind="stable")  # 강좌 5개 이상 시작하는 시각 = 몰리는 정각
    mtc = np.full(len(d), 999.0)
    for wd, g in big.groupby("weekday"):
        at = (d["weekday"] == wd).values
        i = np.searchsorted(g.m.values, arrive[at])  # 첫 m ≥ a (없으면 999)
        mtc[at] = np.where(i < len(g), g.m.values[np.minimum(i, len(g) - 1)] - arrive[at], 999.0)
    d["min_to_class"] = mtc
    d["sub_eve"], d["sub_cls"] = subway_rush(d)
    cats = cats or {c: sorted(d[c].astype(str).unique()) for c in CAT_COLS}  # astype("category") 와 같은 정렬 → 기존 코드 그대로
    for c in CAT_COLS:
        d[c + "_c"] = pd.Categorical(d[c].astype(str), categories=cats[c]).codes
    d.attrs["cats"] = cats
    d["trip"] = d["date"] + d["route"] + d["stop"] + d["plate"] + d["arrive_time"]
    d["w"] = 1.0 / d.groupby("trip")["trip"].transform("size")
    # 규칙: 지금 재차 + 정차 중 미반영 몫 + 남은 구간 순승차(오늘 실측과 CSV 학기평균의 축소 평균).
    #   CSV 고정은 휴일(9/24 추석)에 persistence 보다 나빠짐 → 오늘 실측이 쌓일수록 CSV 에서 벗어나게.
    d["rule"] = d["r_now"] + d["q_eb"] + d["q_pending"].fillna(0)
    d["is_peak"] = ((d["class_board_win"] >= PEAK_CLASSES) | ((arrive < PEAK_AM_END) & (win(0, 35) >= PEAK_CLASSES_AM))).astype(int)
    d["cap"] = row_capacities(d)
    if "ahead_load" in d:  # 11-16 앞차가 정원의 몇 %로 갔나(차종 모르면 일반차)
        abt = pd.to_numeric(d["ahead_bt"], errors="coerce").fillna(0).astype(int).astype(str)
        d["ahead_fill"] = pd.to_numeric(d["ahead_load"], errors="coerce").values / np.array([cap(r, b) for r, b in zip(d["route"], abt)])
    d["fill_ratio"] = d["r_now"] / d["cap"]
    if training:  # 학습 표는 새로 만든 열도 32비트로(서비스 몇 행은 그대로)
        for c, t in d.dtypes.items():
            if t == np.float64:
                d[c] = d[c].astype(np.float32)
            elif t == np.int64:
                d[c] = d[c].astype(np.int32)
    return d


def folds(d):
    days = sorted(d["date"].unique())
    if len(days) >= MIN_DAYS:
        key, blocks = d["date"], np.array_split(np.array(days), FOLDS + 2)
        note = f"날짜 블록 전진 검증 ({len(days)}일)"
    else:
        start = (d["date"] + " " + d["time"]).groupby(d["trip"]).min().sort_values()
        key, blocks = d["trip"], np.array_split(start.index.values, FOLDS + 2)
        note = f"⚠ 점검용(날짜 {len(days)}일): 운행 시간순 블록 전진 검증 — 성능 수치로 인용 금지"
    print(note)
    for i in range(2, FOLDS + 2):
        if len(blocks[i]):  # 날짜가 FOLDS+2 보다 적으면 빈 블록이 생김(5일 → 6조각) — 건너뜀
            yield d[key.isin(np.concatenate(blocks[:i]))], d[key.isin(blocks[i])]


def thresholds(df):
    C = row_capacities(df)[:, None]
    return C - NS[None, :] - 1 + df["off_csv"].values[:, None]


def empirical_p(res, center, thr):
    res = np.sort(res)
    return np.stack([np.searchsorted(res, t - c, side="right") / len(res) for c, t in zip(center, thr)])


def quantile_p(Q, thr, QS=QS):
    Q = np.sort(Q, axis=1)
    lo, hi = QS[0] / 2, 1 - (1 - QS[-1]) / 2
    return np.stack([np.interp(t, q, QS, left=lo, right=hi) for q, t in zip(Q, thr)])


def metrics(point, Pm, te):
    y, w = te["y"].values, te["w"].values
    board = (y[:, None] <= thresholds(te)).astype(float)
    W = np.repeat(w[:, None], len(NS), axis=1)
    hi, lo = Pm >= 0.9, Pm <= 0.3
    return dict(mae=np.sum(w * np.abs(point - y)) / np.sum(w),
                brier=np.sum(W * (Pm - board) ** 2) / np.sum(W),
                hi_share=hi.mean(), hi_ok=board[hi].mean() if hi.any() else np.nan,
                lo_ok=board[lo].mean() if lo.any() else np.nan)


# 11-16: 수업 시간 추가 — 녹십자 7~10시, 큰 수업 10분 전 안에 도착하는 버스의 37.5%가 화면보다 10명+ 더 타고 온다(45분+ 전은 11.6%)
F0 = ["pos_dwell", "pos_frac", "q_pending", "dwell_sec", "r_now", "stop_c", "route_c", "minute",
      "class_board_win", "class_next30", "min_to_class"]
F0_V1 = ["pos_dwell", "pos_frac", "q_pending", "r_now", "stop_c", "route_c", "minute"]  # 11-10 이전 모델(정차 시간 없음)


def pending_stop(d):
    """바로 앞(k=0) 버스가 앞 정류장(s−1)에서 아직 태우는 중일 수 있는가 → 넓은(정차) 분포.
    정차 중, 위치 결측(11-04), 위치가 s−1 보다 뒤(11-10: 도착 정보는 '바로 앞'인데 위치 갱신이 늦어 아직 2번출구 전 —
    주행으로 보면 범위 20~20명·100% 로 과신했다. 41일 중 이 경우 10명+ 증가 5.8%, 주행은 0.6%),
    앞 정류장을 떠난 지 REFLECT_SEC 초 안(11-25: 그 정류장 승하차가 아직 인원에 없다 — build_dataset 의 q_pending 과 같은 상태)."""
    sect = pd.to_numeric(d["pos_sect"], errors="coerce").values if "pos_sect" in d else np.full(len(d), np.nan)
    run = pd.to_numeric(d["run_sec"], errors="coerce").values if "run_sec" in d else np.full(len(d), np.nan)
    return (d["pos_dwell"].values != 0) | (sect < pd.to_numeric(d["stop"], errors="coerce").values - 1) | (run <= REFLECT_SEC)


LONG_DWELL = 60  # 이 이상 앞 정류장에 서 있으면 따로(11-10: 2번출구 60초+ 정차 → 녹십자 도착 +7명, 짧은 정차보다 넓게 흩어짐)
# 바로 앞 잔차 분포를 정류장별로 따로 둘 최소 표본. 11-16: 여섯 정류장을 합친 '주행' 분포는 인원이 이미 갱신된 정류장 위주라
#   거의 0 폭인데, 녹십자는 2번출구를 막 떠나 인원이 아직 안 바뀐 순간이 '주행'이라 범위 10~10명·100% 로 과신했다(실제 +10~24).
RES0_STOP_MIN = 200
RUSH_MIN = 20  # 큰 수업 시작까지 이 분 이하로 남은 바로 앞 버스는 정류장별 '수업 직전' 분포를 따로(몰리면 넓게 흩어짐)


def class_rush(d):
    return pd.to_numeric(d["min_to_class"], errors="coerce").values <= RUSH_MIN if "min_to_class" in d else np.zeros(len(d), bool)


def residual_group(d, res0_keys):
    """바로 앞 버스 잔차 분포 고르기: 'long'(앞 정류장 오래 정차) / True(정차·위치 불확실) / False(지나 달리는 중).
    'long' 이 없는 예전 모델은 True·False 만 쓴다."""
    pend = pending_stop(d)
    long_ = pend & (pd.to_numeric(d["dwell_sec"], errors="coerce").fillna(0).values >= LONG_DWELL) if "dwell_sec" in d and "long" in res0_keys else np.zeros(len(d), bool)
    return {"long": long_, True: pend & ~long_, False: ~pend}


def fit(tr, feats):
    """규칙 잔차를 XGB(점: MAE, 확률: 다분위수)로 학습. 바로 앞(k=0)은 전용 모델."""
    Xtr, dtr, kw = tr[feats].astype(np.float32), tr.y.values - tr.rule.values, dict(XGB_KW)
    m = dict(feats=feats, qs=QS,
             pt=xgb.XGBRegressor(objective="reg:absoluteerror", **kw).fit(Xtr, dtr, sample_weight=tr.w),
             qm=xgb.XGBRegressor(objective="reg:quantileerror", quantile_alpha=QS, **kw).fit(Xtr, dtr, sample_weight=tr.w),
             m0=None)
    # 바로 앞(k=0): 앞 정류장(s−1)에 정차 중일 때만 그 정류장 승하차가 미반영이고, 구간 진행률(pos_frac)에 따라
    #   변화가 크게 다름(09-24 실측: frac 0.3~0.6 이면 평균 +3.9, 0.6+ 면 −2.3). → k=0 전용 얕은 중앙값 모델,
    #   확률은 그 모델 잔차의 (정차 여부) 조건 경험분포. 달리는 중이면 모델도 거의 0 을 냄(오차 0.12).
    tk = tr[tr.stops_away == 0]
    if len(tk) >= 50:
        m["f0"] = F0
        m["m0"] = xgb.XGBRegressor(objective="reg:absoluteerror", **kw).fit(tk[F0].astype(np.float32), tk.y - tk.r_now, sample_weight=tk.w)
        res0 = tk.y.values - tk.r_now.values - m["m0"].predict(tk[F0].astype(np.float32))
        groups = residual_group(tk, ("long",))
        m["res0"] = {k: np.sort(res0[g] if g.sum() >= 20 else res0) for k, g in groups.items()}
        rush = class_rush(tk)
        for (r, s), at in tk.groupby(["route", "stop"]).indices.items():  # 정류장별 분포가 충분하면 그것을 먼저
            for k, g in groups.items():
                for suffix, sel in (("", g[at]), ("|rush", g[at] & rush[at])):
                    if sel.sum() >= RES0_STOP_MIN:
                        m["res0"][f"{r}|{s}|{k}{suffix}"] = np.sort(res0[at][sel])
    m["gain_q"] = gain_table(tr)
    return m


GAIN_Q = np.linspace(0, 1, 41)


def gain_slot(d):
    return ((d.minute.values + np.nan_to_num(d.eta.values.astype(float)) / 60) // 30).astype(int)


def gain_table(tr):
    """1~2정류장 전 조회에서 도착까지 실제로 늘어난 인원(y − 지금 재차)의 분위수 — (노선, 정류장, 거리, 30분 칸)별.
    11-04: 몰림 시간(2번출구 08:45 등)엔 한 정류장에서 +30명도 생겨 모델 분위수가 과신했다(15명+ 몰림의 55%가 90% 위쪽 초과).
    예측 확률을 이 경험 분포로 계산한 값 이하로 낮춘다 → 몰림 시간 '여유' 오류 5.4%→3.6%, 평균 P 0.95→0.92(실제 0.92)."""
    x = tr[tr.stops_away.between(1, 2) & tr.y.notna() & tr.r_now.notna()]
    gain = (x.y - x.r_now).values
    out = {}
    for key, idx in pd.Series(range(len(x))).groupby([x.route.values, x.stop.values, x.stops_away.values.astype(int), gain_slot(x)]).groups.items():
        if len(idx) >= 30:
            out["|".join(map(str, key))] = np.quantile(gain[idx], GAIN_Q).tolist()
    return out


TYPICAL_TH = 0.98  # 장애 대체 안내('평소 이 시간')의 '여유' 기준. 11-05 시험(10/26~11/04): 0.80 이면 앞 3명 '여유'인데 못 탐 0.7%(혼잡 1.4%), 0.98 이면 0.2%(0.3%)
TYPICAL_MIN = 20   # 칸에 운행이 이보다 적으면 더 넓은 칸(시 → 요일유형)으로


def typical_table(d):
    """API 장애로 실시간 정보가 없을 때 쓰는 '평소 이 시간' 표 (11-05).
    키 '노선|정류장|wkd·sat|30분칸' · '…|h시' · '노선|정류장|wkd·sat' → p[N] = 과거 도착 중 앞 N명이어도 탈 수 있었던 비율(N=0..40),
    gap = 같은 날 연속 도착 간격 중앙값(분), n = 운행 수. 운행(버스 1대가 정류장에 도착)마다 한 번만 센다."""
    x = d.groupby("trip", sort=False).head(1)
    a = pd.to_timedelta(x["arrive_time"], errors="coerce").dt.total_seconds().values
    ok = np.isfinite(a)
    x, a = x[ok], a[ok]
    b = x["y"].values[:, None] <= thresholds(x)
    t = pd.DataFrame({"route": x["route"].values, "stop": x["stop"].astype(str).values,
                      "day": np.where(x["weekday"].values == "토", "sat", "wkd"),
                      "slot": (a // 1800).astype(int).astype(str), "hour": "h" + (a // 3600).astype(int).astype(str),
                      "date": x["date"].values, "a": a})
    t["gap"] = t.sort_values("a").groupby(["date", "route", "stop"])["a"].diff() / 60  # 인덱스로 제자리에 붙음
    t.loc[t["gap"] >= 60, "gap"] = np.nan
    out = {}
    for keys in (["route", "stop", "day", "slot"], ["route", "stop", "day", "hour"], ["route", "stop", "day"]):
        for k, idx in t.groupby(keys).groups.items():
            if len(idx) >= TYPICAL_MIN:
                pos = t.index.get_indexer(idx)
                gap = t["gap"].values[pos]
                out["|".join(map(str, k))] = {"p": np.round(b[pos].mean(0), 4).tolist(), "n": int(len(pos)),
                                              "gap": round(float(np.nanmedian(gap)), 1) if np.isfinite(gap).any() else None}
    return out


def predict(m, te, quantiles=False):
    """(점 예측, P(탑승) 행렬 [행 × N=0..40]). quantiles=True 면 도착재차 분위수(QS)도."""
    Xte = te[m["feats"]].astype(np.float32)
    # 예측 대상은 API 재차. 잠정 정원으로 자르면 초과값을 숨기고 확률·구간 폭을 왜곡한다.
    point = np.maximum(te.rule.values + m["pt"].predict(Xte), 0)
    Q = np.sort(np.maximum(m["qm"].predict(Xte) + te.rule.values[:, None], 0), axis=1)
    thr = thresholds(te)
    qs = m.get("qs", QS)  # 모델마다 분위수 개수가 다를 수 있음(19 → 9, 10-01) — 모델에 저장된 값으로
    Pm = quantile_p(Q, thr, qs)
    gq = m.get("gain_q") or {}
    if gq:  # 1~2정류장 전: 과거 같은 칸의 실제 증가 분포로 낸 확률보다 높게 말하지 않는다(몰림 과신 방지)
        for i, key in enumerate(zip(te.route.values, te.stop.values, te.stops_away.values, gain_slot(te))):
            q = gq.get(f"{key[0]}|{key[1]}|{int(key[2])}|{key[3]}") if 1 <= key[2] <= 2 else None
            if q is not None and np.isfinite(te.r_now.values[i]):
                Pm[i] = np.minimum(Pm[i], np.interp(thr[i] - te.r_now.values[i], q, GAIN_Q, left=0, right=1))
    k0 = te.stops_away.values == 0
    if k0.any() and m["m0"] is not None:
        te0 = te[k0]
        f0 = m.get("f0", F0_V1)  # 모델이 학습한 입력 그대로(이전 모델과 호환)
        point[k0] = np.maximum(te0.r_now.values + m["m0"].predict(te0[f0].astype(np.float32)), 0)
        # 11-04: 위치 API 가 빠지면 정차 중인 차도 '주행'으로 봐 P 0.92→0.99 로 과신했다 → 결측은 정차 분포로
        stop_key = te.route.astype(str).values + "|" + te.stop.astype(str).values
        rush = class_rush(te)
        for key, sel in residual_group(te, m["res0"]).items():
            for sk in np.unique(stop_key[k0 & sel]):
                for r_ in (False, True):
                    me = k0 & sel & (stop_key == sk) & (rush == r_)
                    if not me.any():
                        continue
                    # 수업 직전 → 정류장 → 전체 순. 없는 키(예전 모델·적은 표본)는 다음 것으로
                    res = m["res0"].get(f"{sk}|{key}|rush") if r_ else None
                    res = res if res is not None else m["res0"].get(f"{sk}|{key}", m["res0"][key])
                    Pm[me] = empirical_p(res, point[me], thr[me])
                    Q[me] = np.maximum(point[me, None] + np.quantile(res, qs)[None, :], 0)
    return (point, Pm, Q) if quantiles else (point, Pm)


def run(tr, te, feats):
    return predict(fit(tr, feats), te)


SEGS = {"바로 앞": (0, 0), "1~2정류장 전": (1, 2), "3정류장+ 전": (3, 99)}
TARGET = {"평소": 0.97, "수업 직전": 0.995}  # '여유' 표시 → API 기준 계산 탑승률 목표. 수업 직전 피크는 더 엄격
# 11-26: 수업 직전 0.98 → 0.995. 날짜 분할로 고른 기준이 처음 보는 날엔 0.5%p 안팎 낮게 나와(0.99 목표 → 실제 98.9~99.1%) 99%를 넘기려 0.995


def pick_thresholds(Pm, B, K, peak):
    """(시간대 × 거리) 칸마다 '여유' 정확도 ≥ 목표를 지키면서 표시가 가장 많이 뜨는(가장 낮은) 기준.
    칸의 표시 건수가 30 미만이면 기준을 못 정함(데이터 부족)."""
    out = {}
    for pname, pm in (("평소", ~peak), ("수업 직전", peak)):
      for name, (a, b) in SEGS.items():
        m = (K >= a) & (K <= b) & pm
        tgt = TARGET[pname]
        if m.sum() < 30:
            out[(pname, name)] = ("부족", 0.0, np.nan)
            continue
        ok = [th for th in np.arange(0.80, 0.995, 0.01)
              if ((Pm >= th) & m).sum() >= 30 and B[(Pm >= th) & m].mean() >= tgt]
        th = min(ok) if ok else None
        out[(pname, name)] = (th, ((Pm >= th) & m).sum() / m.sum() if th else 0.0, B[(Pm >= th) & m].mean() if th else np.nan)
    return out


def main():
    d = features()
    rows, keep = [], []
    for tr, te in folds(d):
        rule_res = tr.y.values - tr.rule.values
        rows.append(("persistence", metrics(te.r_now.values, (te.r_now.values[:, None] <= thresholds(te)).astype(float), te)))
        rows.append(("규칙 + 잔차분포", metrics(te.rule.values, empirical_p(rule_res, te.rule.values, thresholds(te)), te)))
        feats = []
        for g, cols in GROUPS.items():
            feats = feats + cols
            point, Pm = run(tr, te, feats)
            rows.append((f"XGB {g}", metrics(point, Pm, te)))
        keep.append((Pm, (te.y.values[:, None] <= thresholds(te)).astype(float),
                     np.repeat(te.stops_away.values[:, None], len(NS), 1),
                     np.repeat((te.is_peak.values == 1)[:, None], len(NS), 1)))  # 전체 피처 모델
    r = pd.DataFrame([dict(model=m, **v) for m, v in rows]).groupby("model", sort=False).mean()
    r.columns = ["MAE", "Brier", "'여유' 비율", "'여유'→탑승", "'어려움'→탑승"]
    with pd.option_context("display.float_format", "{:.3f}".format, "display.width", 140):
        print(r)
    Pm, B, K, PK = (np.concatenate(x) for x in zip(*keep))
    print(f"\n'여유' 기준 (목표 API 기준 계산 탑승: " + ", ".join(f"{k} ≥ {v:.0%}" for k, v in TARGET.items()) + ", 그중 가장 많이 뜨는 기준)")
    for (pname, name), (th, share, ok) in pick_thresholds(Pm, B, K, PK).items():
        msg = ("데이터 부족 → 기준 미정" if th == "부족" else
               f"P ≥ {th:.2f} → '여유' {share:5.1%} 표시, API 기준 계산 탑승 {ok:5.1%}" if th else "목표 달성 불가 → '여유' 표시 안 함")
        print(f"  {pname:6} {name:10} {msg}")


if __name__ == "__main__":
    main()
