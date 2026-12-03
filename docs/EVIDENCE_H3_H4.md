# Minh chứng H3/H4 sau góp ý Week 4 (mục 1–2): lưu tạm, chưa phải report

> File tạm, gom mọi minh chứng (hình, bảng, dòng dữ liệu thô, log, hash) cho phần H3/H4.
> Report LNCS sẽ viết sau. Text tiếng Anh soạn sẵn cho report: [REPORT_H3_H4.md](REPORT_H3_H4.md).
> Mọi số liệu dưới đây đều truy được: hình/bảng → file thô `results/raw/` → lệnh → commit (cột R# trong
> [RESULTS_MANIFEST.csv](../results/RESULTS_MANIFEST.csv)).
>
> **Trạng thái (03/12/2026):** đã chạy xong và commit ở **9f8fd3c** (manifest trỏ tới commit này). Dữ liệu thô
> được tạo trước khi commit nên cột `git_commit` trong `results/raw/` ghi `uncommitted (base e540f8d)`; SHA-256 của
> contract và script trong `results/logs/*_meta.json` trùng với file trong 9f8fd3c (mục 7).

## Mục lục
1. [Góp ý và cách giải quyết](#1-góp-ý-và-cách-giải-quyết)
2. [Biến thể contract](#2-biến-thể-contract)
3. [H3: hash thêm được gì (T1-03, T2-01)](#3-h3-hash-thêm-được-gì)
4. [H4: hash tốn bao nhiêu (T2-01, T5-01)](#4-h4-hash-tốn-bao-nhiêu)
5. [Kiểm thử (Ape, 124 test)](#5-kiểm-thử)
6. [Pilot chạy lại (v3)](#6-pilot-chạy-lại-v3)
7. [Môi trường, thời gian chạy, hash mã nguồn](#7-môi-trường-thời-gian-chạy-hash)
8. [Lệnh tái lập](#8-lệnh-tái-lập)
9. [Danh mục file minh chứng](#9-danh-mục-file-minh-chứng)
10. [Việc còn lại](#10-việc-còn-lại)

---

## 1. Góp ý và cách giải quyết

| # | Góp ý Week 4 (mức Cao) | Đã làm | Minh chứng chính |
|---|---|---|---|
| 1 | Baseline B quá yếu nên H3 hiển nhiên đúng. Cần baseline "lập trình viên bình thường": lưu energy, start, cờ settled, không hash; đo hash thêm được gì và tốn bao nhiêu | Thêm **B2** = (không hash, cờ settled, lưu energy/start). T1-03 đo 7 loại tấn công × 200 lần trên B, B2, F, F2 | Hình 1, Hình 2, Bảng 3.1 |
| 2 | F lưu energy/start thừa (đã nằm trong recordHash, khoảng 44k gas). Cho quote nhận payload; đo biến thể chỉ-hash trong T2-01 và T5-01 | Thêm **F2** = (hash, cờ settled, không lưu plain). Thêm view `quote_payload(p)`. Đo F2 trong T2-01 (1.000 phiên) và T5-01 (3 kích thước state) | Hình 3, Hình 4, Bảng 4.1–4.3 |

Các thay đổi so với kế hoạch Week 4 ghi trong [results/DEVIATIONS.md](../results/DEVIATIONS.md), dòng 2–7.

## 2. Biến thể contract

Một mã nguồn `ChargeLedger.vy` cho 6 biến thể qua 3 cờ immutable. Hai bản sao giống hệt nhau
(SHA-256 `4710a14a…21989271`):
[ape_project/contracts/ChargeLedger.vy](../ape_project/contracts/ChargeLedger.vy),
[pilot/contracts/ChargeLedger.vy](../pilot/contracts/ChargeLedger.vy).

| Biến thể | HASH_CHECK | ONE_TIME | STORE_PLAIN | Vai trò | Slot ghi thêm so với B |
|---|:-:|:-:|:-:|---|---|
| B | – | – | – | baseline yếu (Week 4) | 0 |
| H | x | – | x | ablation: hash, không cờ settled | 3 (hash, energy, start) |
| G | – | x | – | ablation: chỉ cờ settled | settled (lúc pay) |
| F | x | x | x | ChargeLedger theo Week 4 | 3 + settled |
| **B2** | – | x | x | baseline mạnh (góp ý 1) | 2 (energy, start) + settled |
| **F2** | x | x | – | chỉ hash (góp ý 2) | 1 (hash) + settled |

Thay đổi trong contract:
* Constructor: `(token, rates[3], service_fee, hash_check, one_time, store_plain)`.
* Hàm nội bộ `_verify(p, ref)` dùng chung cho `pay_session` và `quote_payload`: kiểm cờ settled → hash → energy/start.
* View mới `quote_payload(p: Payload) -> uint256`: chạy mọi kiểm tra bản ghi của `pay_session` (trừ người gọi) rồi trả số tiền.
* Chi phí đo được của thay đổi (DEVIATIONS dòng 3): gas register không đổi, gas pay +115, deploy 1.215.951 → 1.293.351, runtime 4.848 → 5.207 byte.

---

## 3. H3: hash thêm được gì

### Hình 1: tỷ lệ thanh toán bị chấp nhận theo loại tấn công (T1-03, R1–R3)

![Fig T1-03](../results/figures/Fig_T1-03_acceptance_by_class.png)

*Nguồn: `results/tables/Tab_T1-03_acceptance.csv` ← `results/raw/T1-03_attempts.csv` (5.600 dòng).
File vector cho report: `results/figures/Fig_T1-03_acceptance_by_class.pdf`.*

**Bảng 3.1: số lần được chấp nhận / 200** (`Tab_T1-03_accepted_matrix.csv`)

| Loại tấn công | Ảnh hưởng hóa đơn? | B | B2 | F | F2 | Lý do revert (trong raw) |
|---|---|---:|---:|---:|---:|---|
| duplicate | có (trừ tiền lần 2) | 200 | 0 | 0 | 0 | B2/F/F2: `already settled` ×200 |
| energy | có | 200 | 0 | 0 | 0 | B2: `energy mismatch`; F/F2: `hash mismatch` |
| start minute | không (giá chốt lúc đăng ký) | 200 | 0 | 0 | 0 | B2: `start mismatch`; F/F2: `hash mismatch` |
| post id | không | 200 | **200** | 0 | 0 | F/F2: `hash mismatch` |
| hist. gross | không | 200 | **200** | 0 | 0 | F/F2: `hash mismatch` |
| hist. paid | không | 200 | **200** | 0 | 0 | F/F2: `hash mismatch` |
| schema tag | không | 200 | **200** | 0 | 0 | F/F2: `hash mismatch` |

* Khoảng tin cậy 95% chính xác (Clopper-Pearson): 200/200 → [98,17%; 100%], 0/200 → [0%; 1,83%].
* `quote_payload` khớp `pay_session` trong **5.600/5.600** lần thử (cột `quote_payload_reverted` so với `accepted`).
* B với tấn công energy: 134/200 lần làm thay đổi số tiền (61 lần thu thiếu, tổng −13.262 fen; 73 lần thu thừa,
  tổng +15.137 fen); 66 lần không đổi số tiền sau làm tròn.
* Mỗi biến thể dùng cùng phiên và cùng đột biến (seed 7001–7007), ledger mới cho mỗi (biến thể, loại).

**Trích dòng thô** (`results/raw/T1-03_attempts.csv`, loại energy, 2 lần thử đầu; không có UserID):

```
variant,attack_class,seed,attempt,sample_id,source_row,field,original,mutated,honest_amount,submitted_amount,accepted,revert_reason,payer_debit,quote_payload_reverted
B,energy,7002,1,S0963,257127,energy,24860,25860,2261,2351,1,,2351,0
B,energy,7002,2,R053,96568,energy,15740,19452,1439,1773,1,,1773,0
B2,energy,7002,1,S0963,257127,energy,24860,25860,2261,2351,0,energy mismatch,0,1
B2,energy,7002,2,R053,96568,energy,15740,19452,1439,1773,0,energy mismatch,0,1
F,energy,7002,1,S0963,257127,energy,24860,25860,2261,2351,0,hash mismatch,0,1
F,energy,7002,2,R053,96568,energy,15740,19452,1439,1773,0,hash mismatch,0,1
F2,energy,7002,1,S0963,257127,energy,24860,25860,2261,2351,0,hash mismatch,0,1
F2,energy,7002,2,R053,96568,energy,15740,19452,1439,1773,0,hash mismatch,0,1
```

Đếm lại từ raw (đếm theo nhóm variant | class | accepted | revert_reason; mỗi nhóm đúng 200 dòng):

```
200 B  | * (7 loại)                        | acc=1 |
200 B2 | duplicate                          | acc=0 | already settled
200 B2 | energy                             | acc=0 | energy mismatch
200 B2 | start                              | acc=0 | start mismatch
200 B2 | post_id/hist_gross/hist_paid/schema_tag | acc=1 |   (mỗi loại 200)
200 F  | duplicate                          | acc=0 | already settled
200 F  | 6 loại sửa trường                  | acc=0 | hash mismatch  (mỗi loại 200)
200 F2 | duplicate                          | acc=0 | already settled
200 F2 | 6 loại sửa trường                  | acc=0 | hash mismatch  (mỗi loại 200)
```

### Hình 2: ma trận lạm dụng 16 ca × 6 biến thể (T2-01, R4)

![Fig T2-01 matrix](../results/figures/Fig_T2-01_abuse_matrix.png)

*Nguồn: `results/raw/T2-01_matrix.csv` (96 dòng, có cột `predicted_blocked` và `observed_blocked`).
Quy tắc dự đoán: `experiments/run_h3_h4.py::predicted_blocked`.*

* Quan sát = dự đoán ở **96/96 ô**. Số ca bị chặn / 16: B 9, G 10, **B2 12**, H 15, **F2 16**, F 16.
* B2 chặn thanh toán lặp, sửa energy/start, nhưng **chấp nhận** sửa post id, historical gross/paid, schema tag (A10–A13).

### Kết luận H3 (để đưa vào report)
* H3 đã đăng ký: **được ủng hộ** (B 200/200 ở cả 7 loại; F 0/200 ở cả 7 loại). Đúng như góp ý, so sánh với B là yếu.
* H3b (thêm sau góp ý, khám phá, không đăng ký trước): **được ủng hộ**. B2 đã chặn mọi tấn công làm sai số tiền;
  hash chỉ thêm bảo vệ **toàn vẹn bản ghi** cho các trường không vào hóa đơn (12/16 → 16/16).

---

## 4. H4: hash tốn bao nhiêu

### Hình 3: gas mỗi phiên = register + pay (T2-01, R5–R8)

![Fig T2-01 gas](../results/figures/Fig_T2-01_gas_per_session.png)

*Nguồn: `results/tables/Tab_T2-01_gas.csv`, `Tab_T2-01_paired_ratio.csv` ← `results/raw/T2-01_gas.csv`
(12.000 dòng = 6 biến thể × 1.000 phiên × 2 hàm).*

**Bảng 4.1: gas trung bình** (1.000 phiên mỗi biến thể; pay tới người nhận đã có token, n = 990)

| Biến thể | register | pay (đã có token) | pay (người nhận mới, n=10) | mỗi phiên | SD phiên | hóa đơn đúng |
|---|---:|---:|---:|---:|---:|---:|
| B | 124.116 | 58.352 | 75.454 | 182.469 | 44 | 1000/1000 |
| G | 124.116 | 80.633 | – | 204.750 | 44 | 1000/1000 |
| H | 190.683 | 65.318 | 82.420 | 256.002 | 44 | 1000/1000 |
| B2 | 168.490 | 85.046 | – | 253.537 | 44 | 1000/1000 |
| **F2** | 146.309 | 83.186 | – | 229.496 | 44 | 1000/1000 |
| F | 190.683 | 87.599 | – | 278.283 | 44 | 1000/1000 |

Giá trị đầy đủ (cả cột "pay người nhận mới" cho mọi biến thể, CI, deploy) xem trong `Tab_T2-01_gas.csv`.
Người nhận số dư 0 tốn thêm khoảng +17.102 gas ở mọi biến thể.
Deploy: 1.293.351–1.293.387 gas; runtime 5.207 byte (`results/logs/T2-01_meta.json`).

**Bảng 4.2: tỷ lệ ghép cặp theo phiên** (cùng phiên ở mọi biến thể, n = 990; `Tab_T2-01_paired_ratio.csv`)

| So sánh | Tỷ lệ | Min–max qua 990 phiên | Chênh lệch gas | % |
|---|---:|---|---:|---:|
| F / B | 1,5251 | 1,5249–1,5255 | +95.814 | +52,5% |
| B2 / B | 1,3895 | 1,3893–1,3898 | +71.068 | +38,9% |
| F2 / B | 1,2577 | 1,2576–1,2579 | +47.027 | +25,8% |
| **F2 / B2** | **0,9052** | 0,9051–0,9052 | **−24.041** (rẻ hơn ở 990/990 phiên) | **−9,5%** |
| F / B2 | 1,0976 | 1,0976–1,0977 | +24.746 | +9,8% |

Gas là tất định với cùng đầu vào: chênh lệch giữa hai biến thể giống hệt nhau ở cả 990 phiên, nên khoảng tin cậy
95% co về một điểm. Vì vậy báo cáo min–max thay cho CI.

**Phân rã chênh lệch (paired, R6):**
* F − F2 = +48.787/phiên: +44.374 lúc register (2 slot mới, 2 × 22.100 = 44.200) + 4.413 lúc pay (2 cold read 2 × 2.100 + 2 phép so sánh). Đây chính là phần lưu thừa trong góp ý 2.
* F2 − B2 = −24.041: register ghi 1 slot thay vì 2 (−22.181); pay đọc 1 slot thay vì 2 nhưng thêm SHA-256 256 byte và ABI encode (−1.860).
* G − B = +22.281: cờ settled (1 slot mới lúc pay).

### Hình 4: gas theo số phiên đã lưu (T5-01, R9–R10)

![Fig T5-01 state](../results/figures/Fig_T5-01_gas_vs_state.png)

*Nguồn: `results/raw/T5-01_gas.csv` (720 lệnh gọi = 6 biến thể × 3 kích thước × (20 register + 10 pay mới + 10 pay đã có)).
Vùng xám là ngưỡng đăng ký ±0,5%.*

**Bảng 4.3: so với ước tính Week 4** (chỉ B và F có ước tính; `Tab_T5-01_gas.csv`)

| Biến thể | Hàm | Trạng thái | Ước tính Week 4 | Đo (0 / 100 / 1.000 phiên) | Lệch |
|---|---|---|---:|---|---|
| B | register | new | 123.400 | 124.107 / 124.034 / 124.065 | +0,51% … +0,57% |
| B | pay | người nhận mới | 74.868 | 75.459 / 75.441 / 75.455 | +0,77% … +0,79% |
| B | pay | đã có token | 57.768 | 58.345 / 58.355 / 58.358 | +1,00% … +1,02% |
| F | register | new | 189.700 | 190.675 / 190.601 / 190.633 | +0,48% … +0,51% |
| F | pay | người nhận mới | 103.568 | 104.706 / 104.688 / 104.702 | +1,08% … +1,10% |
| F | pay | đã có token | 86.468 | 87.592 / 87.602 / 87.605 | +1,30% … +1,31% |

* Mọi cấu hình B/F nằm trong **+0,48% … +1,31%** so với ước tính (ngưỡng ±10%).
* Độ lệch lớn nhất giữa 0, 100, 1.000 phiên: **0,059%** (G, register; ngưỡng 0,5%). Đã kiểm lại trên cả 3 kích thước,
  không chỉ nhỏ nhất và lớn nhất.

### Kết luận H4 (để đưa vào report)
* H4 đã đăng ký: **được ủng hộ cho F**: F/B = 1,525 (trong [1,45; 1,60]), độ lệch theo state 0,059%, ước tính lệch ≤ 1,31%.
* Góp ý 2 được xác nhận: mức +45–60% là do cách lưu trữ. F2/B = 1,258 (ngoài khoảng); **F2 rẻ hơn B2 9,5%**.
  H4 phát biểu lại: "so với baseline lưu energy, start và cờ settled (B2), thiết kế chỉ-hash F2 giảm 9,5% gas mỗi phiên;
  bố cục Week 4 (F) tăng 9,8%."
* Đánh đổi của F2: contract không kiểm được tham số `energy_wh`/`start_minute` lúc register có khớp hash hay không
  (F sẽ revert lúc pay). Đây cùng giả định tin tưởng với T4-06.

---

## 5. Kiểm thử

Log: [results/logs/ape_test.log](../results/logs/ape_test.log). Kết quả: **`124 passed, 1 warning in 50.61s`**
(warning là của pydantic_settings, không liên quan contract).

* 14 test Week 4 (`ape_project/tests/test_t3_functional.py`) vẫn đạt sau khi thêm cờ thứ ba.
* 110 test mới trong [ape_project/tests/test_variants.py](../ape_project/tests/test_variants.py):
  cờ của từng biến thể; slot nào được ghi; thanh toán hợp lệ; thanh toán lặp; ma trận sửa trường 6 trường × 6 biến thể
  (kèm lý do revert dự đoán); `quote` của F2 chỉ là máy tính; `quote_payload` khớp `pay_session`; `quote_payload`
  với payload bị sửa (6 × 6); sau khi đã thanh toán; phiên không tồn tại.

## 6. Pilot chạy lại (v3)

`pilot/results_laptop_v3/` (sau khi thêm `quote_payload`; `pilot/results/` và `pilot/results_laptop/` giữ nguyên):
* P1 (F): 1.100/1.100 quote đúng hóa đơn tham chiếu.
* P1b: B2 và F2 thanh toán 1.100/1.100 phiên đúng hóa đơn tham chiếu (0 sai lệch).
* P3: ma trận 96/96 đúng dự đoán. Thời gian chạy 14 phút 55 giây (`pilot_time.txt`).
* Đây là pilot, không gộp với lần chạy chính thức (DEVIATIONS dòng 7).

## 7. Môi trường, thời gian chạy, hash

Máy: i5-12500H (16 luồng), WSL2 Ubuntu 24.04 (kernel 6.6.87.2), 7,6 GiB RAM cho WSL, Python 3.12.3, Anvil 1.5.1
(commit b0a9dd9), Ape 0.8.54, Vyper 0.4.3, web3.py 8.0.0 (`results/logs/env.txt`, `pip_freeze_*.txt`).

| Kịch bản | Thời gian thực | Trạng thái thoát | Log |
|---|---|---|---|
| T1-03 | 12:15 | 0 | `results/logs/T1-03_run.log`, `T1-03_time.txt`, `T1-03_meta.json` |
| T2-01 | 16:03 | 0 | `results/logs/T2-01_run.log`, `T2-01_time.txt`, `T2-01_meta.json` |
| T5-01 | 8:20 | 0 | `results/logs/T5-01_run.log`, `T5-01_time.txt`, `T5-01_meta.json` |

Ba kịch bản chạy song song, mỗi kịch bản một Anvil riêng (cổng 8571–8573).

**SHA-256 (03/12/2026):**

```
4710a14a897753df6608e7b83460d5a512fabbcd379569e8f7338cbd21989271  ape_project/contracts/ChargeLedger.vy
4710a14a897753df6608e7b83460d5a512fabbcd379569e8f7338cbd21989271  pilot/contracts/ChargeLedger.vy
0a4c401b5bddf1dbcf220cea4656296f2412fcb3a4d00f2fccb1d2eaa22e61e7  ape_project/contracts/CLTToken.vy
f11be09f418845c3246f9013d4a25b6bb05b37503cc34769995ce6bb697b507f  experiments/run_h3_h4.py
ec39b89a1f230b2871abc54b555cf8d9f739dfff57d1b58cbdcd56b6d51ac6d3  scripts/aggregate_h3_h4.py
c846a2f33f351552f0f0b54a5f329fba45e294ea8f45a6f6e70fac74c0fa5daf  scripts/make_figures_h3_h4.py
c77a7c699033b098337500b5eec20ca711046f81b5af784b3b1c330cc1389ead  scripts/paper_style.py
5cc3e18f3cf409223fffa25dad691cd3e3e5835b34482a9119d6c20986d3a866  results/raw/T1-03_attempts.csv
863f63274ab1ffcc91afee8c8898631fe5c06bdda66bb7980d83952cab7afe31  results/raw/T2-01_gas.csv
6b2deec1d4b6ab0bf8c20a565f6fe7b1f99b415f4f2fb84694da34cf4b9c55b6  results/raw/T2-01_matrix.csv
42a416781229d99c28617dc7413db08d8b7cf6324853e07d5d1c98c974df63cf  results/raw/T5-01_gas.csv
```

Hash contract và `run_h3_h4.py` ở trên trùng với hash ghi trong `results/logs/*_meta.json` lúc chạy, nghĩa là mã
đang có trong repo đúng là mã đã tạo ra dữ liệu.

## 8. Lệnh tái lập

```bash
# Test (WSL, venv ape; phải activate để vyper có trên PATH vì ~/.vvm trống)
source ~/venvs/ape/bin/activate && cd ape_project && ape test --network ethereum:local:foundry

# Chạy lại 3 kịch bản (venv pilot, khoảng 16 phút song song; ghi đè results/raw)
source ~/venvs/pilot/bin/activate && make runs

# Bảng + hình từ raw (venv results)
source ~/venvs/results/bin/activate && make results
```

## 9. Danh mục file minh chứng

| Loại | File |
|---|---|
| Hình (PDF cho report, PNG 300 dpi cho slide) | `results/figures/Fig_T1-03_acceptance_by_class`, `Fig_T2-01_abuse_matrix`, `Fig_T2-01_gas_per_session`, `Fig_T5-01_gas_vs_state` |
| Bảng (CSV + LaTeX booktabs) | `results/tables/Tab_T1-03_acceptance`, `Tab_T1-03_accepted_matrix`, `Tab_T2-01_matrix`, `Tab_T2-01_gas`, `Tab_T2-01_paired_ratio`, `Tab_T5-01_gas`, `Tab_T5-01_state_spread` |
| Dữ liệu thô | `results/raw/T1-03_attempts.csv` (5.600), `T2-01_gas.csv` (12.000), `T2-01_matrix.csv` (96), `T5-01_gas.csv` (720) |
| Log | `results/logs/` (env, pip freeze ×3, ape_test, *_run, *_time, *_meta) |
| Truy vết | `results/RESULTS_MANIFEST.csv` (R1–R15), `results/DEVIATIONS.md` (dòng 1–7) |
| Mã | contract (2 bản), `ape_project/tests/test_variants.py`, `experiments/run_h3_h4.py`, `scripts/aggregate_h3_h4.py`, `scripts/make_figures_h3_h4.py`, `scripts/paper_style.py` (từ Results Kit), `Makefile` |
| Text report soạn sẵn | `docs/REPORT_H3_H4.md` (tiếng Anh), `docs/CONTRACT_UPDATE.md` (mô tả thay đổi, số pilot) |
| Pilot | `pilot/results_laptop_v3/` (v2 bị thay thế: chuỗi lý do revert lỗi định dạng) |

## 10. Việc còn lại
1. Đã commit (9f8fd3c) và push. Khi nộp report: gắn tag **`v1.0-report`** trên commit nộp bài, kèm GitHub release
   (yêu cầu Week 5).
2. Viết report LNCS trên Overleaf từ mẫu `IS355_Week5_Report_LNCS_Template.zip`; dùng `docs/REPORT_H3_H4.md`, các hình
   `.pdf` và bảng `.tex` ở trên.
3. Các góp ý Week 4 còn mở: 3 (struct packing), 4 (hạ cấp H2/I1), 6 (trình bày).
