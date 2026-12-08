# Day 21 — Bài lab nhóm: Gán nhãn DMS và kiểm tra chất lượng

Làm theo nhóm 4–6 người, khoảng 2,5–3 giờ. Xem [các mốc làm bài](CHECKPOINTS.md) và [hướng dẫn nộp](SUBMISSION.md).

Mỗi người gán nhãn khoảng một giờ. Rubric chấm cả nhãn và quy trình kiểm tra, gồm đo đồng thuận, xử lý ca khó và quyết định QC.

## Bước 0 · Fork và clone repo

Nhóm trưởng mở [repo gốc Day 21](https://github.com/VinUni-AI20k/K5-Track2-Day21-DMS), bấm **Fork**, chọn tài khoản
của mình và [đặt tên repo nhóm](SUBMISSION.md#tên-repo). GitHub tự tạo fork **public** vì repo gốc là public. Nhóm trưởng
mời những thành viên cần quyền push vào fork của nhóm.

Mỗi thành viên mở fork của nhóm, chọn **Code → HTTPS**, sao chép URL và chạy hai lệnh dưới đây. Thay `TAI_KHOAN` và
`TEN_REPO` bằng thông tin của fork.

```sh
git clone https://github.com/TAI_KHOAN/TEN_REPO.git
cd TEN_REPO
```

Trước khi commit, cấu hình Git ngay trong thư mục vừa clone. Dùng tên hiển thị và địa chỉ GitHub
`noreply` ở **Settings → Emails** của tài khoản để giữ email cá nhân ngoài lịch sử repo public.

```sh
git config user.name "TEN_HIEN_THI"
git config user.email "EMAIL_NOREPLY_GITHUB"
git remote get-url origin
```

Kiểm tra `origin` trỏ tới fork của nhóm. Cấu hình tên và email chỉ áp dụng cho bản clone này.

## 1. Bạn sẽ làm gì

Một hệ thống giám sát tài xế (DMS) cần dữ liệu có nhãn đáng tin: trạng thái mắt/miệng/đầu/hướng nhìn theo từng frame,
các sự kiện `yawn`, `eyes_closed`, `phone`, và 50 điểm mốc khuôn mặt. Nhóm bạn đóng vai một đội gán nhãn:

1. gán nhãn 3 clip (16 s, 30 fps) và 12 ảnh landmark trên CVAT chạy ở máy mỗi người: mỗi clip 3 ảnh tổng hợp (đều là ca khó) và 1 ảnh mặt
   người thật từ dataset công khai LaPa (quay nghiêng, bị che hoặc há miệng/biểu cảm mạnh);
2. một thành viên khác gán **độc lập** lại clip c1 và 3 ảnh tổng hợp của nó để đo mức đồng thuận;
3. chạy kiểm tra tự động, xem lại từng flag trên CVAT, sửa lỗi thật, kiểm tra lại;
4. đưa ra quyết định **Release / Hold / Rework** có số liệu và lý do.

Video và 9 ảnh là dữ liệu tổng hợp: tài xế hoạt hình, không có người thật. 3 ảnh còn lại là ảnh thật từ LaPa (mục 4.4).
Nhãn đúng được định nghĩa bởi guideline bên dưới, không phải bởi một model. Giảng viên giữ đáp án (gold); bạn không
xem được gold trước khi nộp.

## 2. Bạn nhận được gì

* `day21-gXX-package.zip` (giảng viên gửi qua kênh của lớp): giải nén ở thư mục gốc repo, tạo `data/manifests/` (clips,
  frame map), `data/prepared/` (3 clip + 12 ảnh anchor), `data/README_day21-gXX.md` (ghi `driver_id` của nhóm, mặt cần
  gán trong ảnh thật) và `data/ATTRIBUTION.md` (nguồn và giấy phép ảnh thật). Gói không có task ID: mỗi người tự tạo task.
* Bộ công cụ `dms_lab` (repo này): `create-tasks`, `export`, `normalize`, `check`, `compare`, `qc`.
* `fixtures/public/`: ví dụ export sạch và export có lỗi, kèm danh sách flag mong đợi.

### Cài công cụ và chạy CVAT

Cài Git, Python 3.10 trở lên, Docker Compose và FFmpeg. Trên Windows, cài
[Docker Desktop với WSL 2](https://docs.docker.com/desktop/setup/install/windows-install/), sau đó làm theo
[hướng dẫn cài CVAT Community](https://docs.cvat.ai/docs/administration/community/basics/installation/).
Mở terminal và kiểm tra `git --version`, `docker compose version`, `ffmpeg -version` và `ffprobe -version`.
Nếu thiếu `ffmpeg` hoặc `ffprobe`, cài [FFmpeg](https://ffmpeg.org/download.html), thêm thư mục `bin` vào PATH và mở terminal mới.

Bản đã chạy thử trên Windows là [CVAT Community v2.75.0](https://github.com/cvat-ai/cvat/releases/tag/v2.75.0).
Chạy CVAT trên máy của bạn rồi mở `http://localhost:8080`. Đăng nhập, vào **Settings → Security** và tạo
[Personal Access Token có quyền ghi](https://docs.cvat.ai/docs/api_sdk/access_tokens/#how-to-create-a-personal-access-token)
để tạo task. Sao chép giá trị token khi CVAT hiển thị.
Phiên tải Docker image đầu tiên có thể mất 15–30 phút.

### Windows PowerShell

Mở PowerShell ở gốc fork đã clone. Đặt gói đề tại đây và thay `gXX` trong lệnh bằng mã được cấp. Ví dụ dưới đây dùng Python 3.11.

```powershell
py -3.11 -m venv .venv
$env:Path = "$((Resolve-Path '.venv\Scripts').Path);$env:Path"
python -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
Expand-Archive -LiteralPath 'day21-gXX-package.zip' -DestinationPath '.'
```

Dòng cập nhật PATH chỉ có hiệu lực trong cửa sổ PowerShell hiện tại. Khi mở cửa sổ mới, chạy lại dòng đó từ gốc repo.
Giải nén một lần trước khi làm bài.

### macOS hoặc Linux

Mở terminal ở gốc fork đã clone, đặt gói đề tại đây và thay `gXX` bằng mã được cấp.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
python -m zipfile -e day21-gXX-package.zip .
```

### Kiểm trước khi tạo task

Mở `.env`, giữ `CVAT_HOST=http://localhost:8080` nếu CVAT chạy ở cổng mặc định và dán giá trị PAT vào
`CVAT_TOKEN`. Toolkit tự thêm tiền tố xác thực. Nếu dùng tên đăng nhập và mật khẩu của CVAT local, để
`CVAT_TOKEN` trống và điền `CVAT_USER` cùng `CVAT_PASSWORD`. Giữ `.env` trên máy và kiểm tra đã có
`data/manifests/clips.csv` dưới gốc repo. Xem [quy tắc dùng dữ liệu và thông tin đăng nhập](RULES.md).

```sh
python -m dms_lab prepare --manifest data/manifests/clips.csv --out data/prepared --seed 21
python -m dms_lab preflight --config config/lab.yaml --cvat on
```

Tiếp tục khi có `0 FAIL` và `[PASS] CVAT auth`. Nếu báo lỗi CVAT, kiểm tra trang `localhost:8080`, token và `.env`
trước khi chạy lại. Lệnh `prepare` kiểm gói đã giải nén và tạo thông tin kiểm tra video trên máy.

Tạo task cho phần việc của bạn (mục 3). Luôn chạy dry-run trước, đọc danh sách task, rồi mới `--apply`:

```bash
python -m dms_lab create-tasks --clips c1                 # annotator A (B: c2, C: c3) — dry-run
python -m dms_lab create-tasks --clips c1 --apply         # tạo day21-gXX-state-gXX-c1 + day21-gXX-landmark-gXX-c1 (4 ảnh)
python -m dms_lab create-tasks --clips c1 --replica 2 --apply   # chỉ người gán độc lập: ...-c1-r2 (video + 3 ảnh tổng hợp)
```

Tiền tố `day21-gXX` lấy từ mã clip trong gói. Chạy lại không tạo trùng. ID task được ghi vào
`data/manifests/tasks.json` trên máy bạn. Một người làm nhiều phần trên cùng máy thì chạy `create-tasks` nhiều lần,
các task được gộp vào cùng một `tasks.json`.

Nếu chạy lại gặp HTTP 429 hoặc timeout khi kiểm frame, đợi CVAT xử lý video rồi chạy lại từng lệnh một.

## 3. Phân vai (luân phiên được, ghi rõ trong README)

| Vai | Việc | Ước tính |
|---|---|---|
| Annotator A | `create-tasks --clips c1`: clip c1 (task state) + task landmark của c1 (3 ảnh tổng hợp + 1 ảnh thật) | ≈ 1 giờ |
| Annotator B | `--clips c2`: clip c2 + task landmark của c2 (3 + 1 ảnh) | ≈ 1 giờ |
| Annotator C | `--clips c3`: clip c3 + task landmark của c3 (3 + 1 ảnh) | ≈ 1 giờ |
| Annotator độc lập | `--clips c1 --replica 2`: clip c1 + 3 ảnh tổng hợp, **không xem** bản của annotator A trước khi xong | ≈ 1 giờ |
| Reviewer / adjudicator | xem từng flag trên CVAT, quyết định `confirmed` / `false_positive` / `unresolved`, phân xử bất đồng giữa 2 người gán c1 | ≈ 45 phút |
| Data engineer / QC | gom zip export của cả nhóm, `normalize`, `check`, `compare`, phiếu QC | ≈ 30 phút |
| Report | `report.md`, README, bảng đóng góp | ≈ 30 phút |

Nhóm 4 người: ba người gán A/B/C, người thứ tư gán bản độc lập; sau khi gán xong, mỗi người nhận thêm một vai
reviewer, QC hoặc report. Ước tính trên áp dụng khi đã làm E1–E4 ở mục 5.1 (khoảng 15 phút).

Đi theo [các checkpoint](CHECKPOINTS.md) để tự kiểm trước khi chuyển sang bước tiếp theo.

## 4. Guideline nhãn (schema lab v1.1)

### 4.1 Video: một track `face_state` cho tài xế

Vẽ **một** rectangle track quanh mặt tài xế từ frame đầu tới frame cuối. Thuộc tính cố định: `role=driver`, `driver_id`
(ghi đúng ID trong `clips.csv`/package, ví dụ `drv-g01`). Thuộc tính thay đổi theo thời gian (đặt trên keyframe; CVAT
giữ giá trị tới keyframe sau):

| Thuộc tính | Giá trị | Quy tắc |
|---|---|---|
| `eye_left`, `eye_right` | open, half, closed, occluded, unknown | trái/phải **theo ảnh**. open: mí che < 20 %; half: 20 % đến < 80 %; closed: ≥ 80 % |
| `eye` | như trên | tổng hợp: một mắt occluded → occluded; một mắt unknown → unknown; cả hai open → open; cả hai closed → closed; half với open/half → half; closed với open/half → **unknown + `review_reason=asymmetric`** |
| `mouth` | closed, talk, yawn, other_open, occluded, unknown | yawn cần xem cả đoạn, không phải mọi lần mở miệng; khẩu trang kín → occluded |
| `head` | front, left, right, down, up, unknown | left/right theo ảnh |
| `gaze` | road, mirror, cluster, side, phone, other, unknown | `phone` chỉ khi thấy rõ đang nhìn điện thoại; cúi đầu nhìn đùi là `other` |
| `review_reason` | none, occlusion, blur, asymmetric, ambiguous_target, ambiguous_action, partial_event, missing_frame, other | bắt buộc khi có trường `unknown`/`occluded` hoặc ca cần xem lại |
| `can_review` | checkbox | bật khi `review_reason ≠ none` |
| `yawn_event`, `eyes_closed_event`, `phone_event` | unknown, true, false | xem 4.2 |

Mặc định của mọi select là `unknown`: chưa gán **không** có nghĩa là false. Khi mặt ra khỏi khung hình, đặt track
`outside` (phím/nút Outside trên CVAT); công cụ chuẩn hóa ghi unknown cho các frame đó, không kéo nhãn qua.

### 4.2 Sự kiện

| Event | Bằng chứng | Ngưỡng ở 30 fps |
|---|---|---|
| `eyes_closed` | `eye=closed` liên tục | > 0,5 s → **≥ 16 frame** (15 frame = 0,5 s là chưa đủ) |
| `yawn` | `mouth=yawn` liên tục | ≥ 1 s → **≥ 30 frame** |
| `phone` | `gaze=phone` liên tục | ≥ 1 s → **≥ 30 frame** |

* Đặt `true` ở frame bắt đầu, `false` ở frame end+1. Thời lượng tính inclusive: n = end − start + 1.
* Đoạn bằng chứng ngắn hơn ngưỡng (ví dụ chớp mắt 4 frame): state vẫn `closed`, event = `false`.
* Bằng chứng không quan sát được (khẩu trang, kính râm, tay che): event = `unknown`. Không nối event qua unknown hay outside.
* Đoạn chạm biên clip (frame 0 hoặc frame cuối): vẫn đặt `true`; nếu ngắn hơn ngưỡng thì thêm `review_reason=partial_event`
  — công cụ sẽ ghi `pending`, không tính là positive.
* Event khác loại được chồng lên nhau; cùng loại thì không.

### 4.3 Landmark: 7 cụm, 50 điểm, cùng một group

Trên mỗi ảnh: một box `face` (thuộc tính `role=driver`, `face_uid` = `<clip_id>-drv`) và 7 skeleton, **tất cả cùng một
group** (chọn các object → Group). Tên cụm và ID theo Bài 3 (không đổi):

| Cụm | ID | Đặt điểm (trái/phải theo ảnh) | Tối thiểu visible |
|---|---|---|---:|
| `longmaytrai` | 0–4 | lông mày trái, từ đầu ngoài → đầu trong, chia đều 0, ¼, ½, ¾, 1 | 3 |
| `longmayphai` | 5–9 | lông mày phải, từ đầu trong → đầu ngoài, chia đều | 3 |
| `songmui` | 10–13 | sống mũi, từ đầu trên → chóp, chia đều | 2 |
| `mattrai` | 14–21 | 14 góc ngoài, 15–17 mi trên ở ¼, ½, ¾ bề ngang, 18 góc trong, 19–21 mi dưới ở ¾, ½, ¼ | 4 |
| `matphai` | 22–29 | 22 góc trong, 23–25 mi trên ở ¼, ½, ¾, 26 góc ngoài, 27–29 mi dưới ở ¾, ½, ¼ | 4 |
| `moingoai` | 30–41 | 30 khoé trái, 31–35 viền trên chia đều (1/6 … 5/6), 36 khoé phải, 37–41 viền dưới từ phải → trái | 6 |
| `moitrong` | 42–49 | 42 khoé trong trái, 43–45 viền trong trên ở ¼, ½, ¾, 46 khoé trong phải, 47–49 viền trong dưới từ phải → trái | 4 |

Trạng thái điểm:

* **visible**: thấy rõ. **occluded**: bị che nhưng còn căn cứ để ước lượng (ví dụ tay che mắt, hình dạng mắt còn suy ra
  được) — vẫn đặt vị trí ước lượng. **outside**: ngoài ảnh hoặc mất căn cứ (môi dưới khẩu trang, mắt sau kính râm).
* Cụm có điểm không visible: đặt `visibility_reason` (mask, sunglasses, hand, out_of_image, blur, …).
* Không xóa điểm, không đặt (0,0): điểm không quan sát được vẫn phải có, ở trạng thái `outside` + lý do.
* Mắt nhắm / môi khép: mi trên và mi dưới trùng nhau là **hợp lệ**.
* Dung sai chấm: visible ±5 px, occluded ±20 px theo từng trục; outside chỉ chấm trạng thái.

### 4.4 Ảnh thật (LaPa)

Mỗi task landmark (một task cho mỗi clip) có 1 ảnh thật, tên `gXX-cNr_lapa_<tên gốc>.jpg`, lấy nguyên bản từ dataset công khai LaPa (ảnh chụp
đời thường, không phải trong xe). Mục đích: luyện gán 50 điểm trên mặt người thật, nơi viền mi, môi và lông mày khó
thấy hơn nhiều so với ảnh tổng hợp. Ba ảnh của nhóm thuộc ba kiểu khó: ảnh của c1 mặt quay nghiêng, của c2 bị che (kính
râm, tay, tóc, micro), của c3 há miệng hoặc biểu cảm mạnh.

* Ảnh có thể có nhiều người. Chỉ gán **một** mặt: mặt có tâm gần điểm ghi trong bảng cuối `data/README_day21-gXX.md`.
* Gán giống hệt mục 4.3: box `face` với `role=driver`, `face_uid=<clip_id>-drv` (ví dụ `g01-c1r-drv`), 7 cụm cùng một
  group, trái/phải theo ảnh. Mặt quay nghiêng: điểm bên má bị khuất vẫn phải có, ở `occluded` (còn ước lượng được) hoặc
  `outside` kèm `visibility_reason`.
* Đặt `visible` / `occluded` / `outside` theo đúng guideline; `check` vẫn kiểm cấu trúc và số điểm visible tối thiểu.
* Chấm: chỉ chấm **vị trí điểm**, so với nhãn gốc của LaPa. Một điểm tính đúng khi cách điểm gốc không quá 8 % khoảng
  cách hai khoé mắt ngoài (điểm 14 và 26), vì mỗi ảnh có cỡ mặt khác nhau. LaPa không có trạng thái visible/occluded
  từng điểm, nên trạng thái điểm trên ảnh thật không bị so với gold. Điểm `outside` hoặc thiếu tính là sai vị trí.
* Nhãn gốc LaPa là công khai. Tra nhãn gốc thay vì tự gán là gian lận và không giúp bạn học được gì: phần ảnh thật chỉ
  chiếm 2/100 điểm.
* Giấy phép: chỉ dùng cho bài lab (mục đích giảng dạy, phi thương mại). Không phát lại, không đưa lên repo public hay
  dịch vụ ngoài (xem `data/ATTRIBUTION.md`). Bài nộp không kèm ảnh, như mọi phần khác.

## 5. Quy trình bắt buộc

Mỗi người gán trên CVAT của máy mình. Zip export (annotations-only, không kèm ảnh) là thứ duy nhất đi giữa các máy. Tên
zip là tên task (`day21-gXX-state-gXX-c1.zip`, `day21-gXX-landmark-gXX-c1.zip`…), nên gom zip của cả nhóm vào một
thư mục không bị trùng.

Kiểm tra và [làm sạch thông tin cá nhân trong bản ZIP dùng cho bài](SUBMISSION.md#kiểm-zip-trước-khi-chuẩn-hóa)
trước khi chia sẻ hoặc chạy `normalize`.

```bash
# 1. Mỗi annotator (A, B, C), gán xong lần 1, trên máy mình:
python -m dms_lab export --out exports/before            # zip các task của mình (hoặc UI: CVAT for video 1.1 / CVAT for images 1.1, tắt "Save images")
python -m dms_lab normalize --input exports/before --out work/before   # tự kiểm phần của mình; NOTE "not in these exports" là bình thường
python -m dms_lab check --input work/before --out reports/before
#    rồi gửi 2 zip trong exports/before/ cho data engineer qua kênh riêng của nhóm

# 2. Data engineer: chép 6 zip của A, B, C vào exports/before/ trên máy mình (cần gói nhóm đã giải nén), rồi
python -m dms_lab normalize --input exports/before --out work/before   # không được còn NOTE "not in these exports"
python -m dms_lab check --input work/before --out reports/before
```

3. Reviewer mở `reports/before/report.html`, tạo thư mục `qc/` và sao chép `reports/before/issues.csv` thành
`qc/review_log.csv`. Điền quyết định review trước khi sửa nhãn. Trên PowerShell, tạo bản đầu bằng hai lệnh sau.

```powershell
New-Item -ItemType Directory -Force -Path 'qc' | Out-Null
Copy-Item -LiteralPath 'reports/before/issues.csv' -Destination 'qc/review_log.csv'
```

```bash
# 4. Annotator sở hữu clip (cột clip_id) sửa trên CVAT của mình, Save, export vào thư mục MỚI, gửi lại
python -m dms_lab export --out exports/after
#    data engineer gom 6 zip mới vào exports/after/ rồi
python -m dms_lab normalize --input exports/after --out work/after
python -m dms_lab check --input work/after --out reports/after

# 5. Overlap: người gán độc lập export bản -r2 và gửi; data engineer đo đồng thuận trên phần chung
python -m dms_lab export --replica 2 --out exports/overlap      # máy người gán độc lập: 2 zip ...-c1-r2
python -m dms_lab normalize --input exports/overlap --out work/overlap
python -m dms_lab compare --ref work/after --pred work/overlap --intersect --out qc/agreement.json
```

Link "open job/frame" trong `report.html` dùng `CVAT_HOST` và task ID của máy chạy `check`. Vì vậy:

* report của chính annotator (bước 1) mở đúng task trên CVAT của người đó: dùng bản này để xem bằng chứng;
* trong report gộp (bước 2), link chỉ đúng cho task trên máy của data engineer. Với clip khác, chuyển flag cho người sở
  hữu clip, mở theo `clip_id` + frame (video) hoặc tên ảnh (landmark) trên CVAT của họ.

`reports/*/report.html` (mở bằng trình duyệt) tự giải thích: mục "Cách đọc báo cáo này" ở đầu trang, bảng giải thích
từng luật (nghĩa, xem gì trên CVAT, cách sửa) ở cuối trang. Mẫu từ buổi demo: `examples/demo_offline/report_before.html`.

`check` trả exit code 0 (không có blocker), 2 (có blocker — vẫn ghi report), 1 (lỗi chạy). Flag là **đề nghị kiểm tra**,
không phải kết luận: `error` = vi phạm quy tắc, `review` = cần người xem. Thử trước với `fixtures/public/` (xem
`fixtures/README.md`).

`qc/review_log.csv`: mỗi dòng là một flag đã xem (ít nhất 3). Cột `status` nhận một trong `confirmed` (lỗi thật, chưa
sửa), `fixed` (lỗi thật, đã sửa trên CVAT), `false_positive` (flag sai, nhãn đúng), `unresolved` (chưa đủ căn cứ);
`decision` ghi ngắn quyết định; `evidence_ref` ghi bằng chứng đã xem (job/frame, điểm, lý do). Dòng thiếu `decision`
hoặc `evidence_ref` không được tính.

Quyết định QC (mục 7.2 slide): tính tỉ lệ lỗi **đã xác nhận** theo từng tầng riêng (frame state, điểm landmark, event —
không cộng mẫu số). Ghi hai file YAML (lần 1 và sau khi sửa), rồi cho công cụ ra quyết định và sinh phiếu QC:

```yaml
# qc/qc_input_after.yaml (ví dụ; qc/qc_input_before.yaml cùng dạng, số liệu của lần 1)
layers:
  - {name: A_state_frames, sample_n: 1410, confirmed_errors: 12}
  - {name: A_landmark_points, sample_n: 600, confirmed_errors: 14}
  - {name: B_events, sample_n: 9, confirmed_errors: 1, critical_unresolved: 0}
permission_ok: true
reference_ok: true        # đã phân xử bất đồng giữa 2 annotator
review_complete: true
```

```bash
python -m dms_lab qc --input qc/qc_input_after.yaml --before qc/qc_input_before.yaml --out qc/qc_summary.json
python -m dms_lab qc --form-template qc/qc_form.csv     # phiếu QC 3: mỗi clip một dòng cho từng mục A1–A8, B1–B7
```

Điền phiếu `qc/qc_form.csv`: cột `result` (`pass` / `fail` / `n/a`), `issue_id` nếu có, `evidence`, `reviewer`,
`reviewed_at`. Ảnh thật (`cNr`) chỉ có các mục landmark A6–A8.

Quy tắc: Hold nếu thiếu quyền/reference/guideline hoặc còn lỗi nghiêm trọng chưa phân xử; Rework toàn lô nếu có lỗi hệ
thống hoặc tầng nào > 10 %; Rework một phần nếu > 5 % đến 10 %; Release nếu mọi tầng ≤ 5 % và đã review xong.

### 5.1 Tự khám phá trên CVAT (sau buổi demo)

Buổi demo chỉ trình chiếu: giảng viên mở nhãn có sẵn, giải thích, chạy pipeline, không thao tác gán nhãn thay bạn.
Các thao tác dưới đây bạn tự mày mò trên task của nhóm, trước khi gán hàng loạt. Không chấm riêng từng bài, nhưng
nếu bỏ qua, các lỗi tương ứng sẽ hiện trong `check` và bị trừ điểm ở rubric. Gặp khó: xem tài liệu CVAT
(Skeleton, Track mode, Attribute annotation), hỏi nhóm khác, rồi mới hỏi giảng viên.

| # | Tự làm | Gợi ý tự kiểm | Demo đã cho xem ở |
|---|---|---|---|
| E1 | Vẽ một cụm skeleton (ví dụ `moingoai`, 12 điểm) đúng thứ tự ID | Export → `normalize`: `landmarks.csv` có đủ ID 30–41, không lệch thứ tự | landmark frame 0 (CAL-01) |
| E2 | Gộp face box và 7 cụm vào cùng một group | Export XML: face box và 7 cụm có cùng `group_id` | landmark frame 0 |
| E3 | Đặt một điểm `outside`, một điểm `occluded`, ghi `visibility_reason` | `normalize`: điểm outside có x,y rỗng, không phải (0,0) | landmark frame 9 (CAL-02) |
| E4 | Trên track `face_state`, đổi một thuộc tính ở frame không phải keyframe để tạo keyframe mới; đặt event true/false đúng `end+1` | `events.csv` có start/end đúng như bạn tính bằng tay | state frame 150, 164, 241 |
| E5 | Export annotations-only bằng UI (tắt "Save images") và bằng lệnh `dms_lab export` | Hai cách cho cùng `states.csv` sau `normalize` | phút 40–43 |
| E6 | Cố ý gieo một lỗi (event ngắn hơn ngưỡng), chạy `check`, bấm link trong `report.html`, sửa, Save, export lại | Flag biến mất, không sinh flag mới | phút 47–55 |
| E7 | Chạy `compare` giữa lần before và after của chính bạn | Đọc được resolved / new / remaining | phút 55–58 |

Sau khi làm xong E6, xoá lỗi đã gieo (hoặc làm trên bản sao) trước khi gán thật.

## 6. Nộp bài

Làm theo [SUBMISSION.md](SUBMISSION.md) để gom bài, kiểm nội dung cần commit và nộp link fork public có tag
`day21-submission` qua LMS. Hạn nộp là **23:59 ngày làm lab, giờ Việt Nam**.

## 7. Rubric (100 điểm + bonus tối đa 20)

| Hạng mục | Điểm | Tiêu chí |
|---|---:|---|
| Nguồn, metadata, schema, ca khó | 10 | quyền/manifest 5, coverage/trace 5 |
| Landmark | 30 | topology/ID/group 10, visibility 10 (ảnh tổng hợp), vị trí và xử lý ca khó 10 (trong đó ảnh thật LaPa 2) |
| State và event | 25 | state đúng 10, interval/threshold/unknown 10, đối chiếu export 5 |
| QC | 25 | độc lập + phân xử 8, chỉ số/mẫu số trước/sau 8, review/fix có bằng chứng 9 |
| Báo cáo và tái lập | 10 | lệnh chạy lại 2, số phiên bản 2, phân tích hạn chế 4, bảng đóng góp 2. Xem [mẫu README bài nộp](SUBMISSION.md#readme-bài-nộp). |
| Bonus công cụ | +10 | PoC chạy được, rule/use case có bằng chứng, không tự sửa nhãn |
| Bonus thực nghiệm | +10 | test có cả valid/invalid, đối chứng, precision/recall hoặc thời gian review, phân tích FP/FN |

Không có điểm cho số lượng flag hay cho việc dùng model mới. Giả mạo kết quả hoặc vi phạm quyền dữ liệu: Hold và xử lý theo
quy chế. Được dùng coding agent, nhưng nhóm phải giải thích được nguyên lý, test, bằng chứng và giới hạn.

## 8. Bonus (chọn tối đa 2, đề mở — không có lời giải sẵn)

Viết checker **chỉ đọc** theo giao diện `dms_lab/student_extensions/protocol.py`, rule ID tiền tố `X_`, chạy bằng
`python -m dms_lab.student_extensions.run --module <module> --input work/after --out reports/x`.

| Hướng | Vấn đề | Cần chứng minh |
|---|---|---|
| A — Geometry | skeleton có cạnh cắt nhau, đảo ID, môi trong ra ngoài môi ngoài | bắt được lỗi seed và lỗi thật; mắt nhắm/môi khép **không** báo nhầm; không dùng ngưỡng pixel cố định cho mọi cỡ mặt |
| B — Temporal | nhãn nhảy 1–2 frame, event bị ngắt/kéo dài, drift | tìm biên sai, 15/16 frame, unknown; đo số báo nhầm |
| C — Eye signal | EAR / PERCLOS mâu thuẫn nhãn | EAR theo ánh xạ slide (`config/skeleton50.yaml` → `ear`), mẫu số nhỏ/điểm không visible = không hợp lệ; PERCLOS proxy có coverage, không diễn giải clip 16 s như PERCLOS 60 s |
| D — CVAT extension | reviewer mất thời gian tìm lỗi | hàng đợi review (HTML/FastAPI) mở đúng job/frame, đánh dấu đã xem; không sửa dữ liệu ngoài phạm vi |
| E — AI assist | gán tay tốn thời gian | so sánh thủ công vs có gợi ý trên cùng tập con: thời gian sửa, NME, lỗi ca khó; model chạy local, không gửi ảnh ra ngoài |

Mỗi bonus phải có: ít nhất một tài liệu kỹ thuật đã đọc, test có ca hợp lệ và ca lỗi, số liệu precision/recall hoặc thời
gian, và phân tích false positive/negative.

## 9. Tham khảo

* CVAT skeletons: https://docs.cvat.ai/docs/annotation/manual-annotation/shapes/skeletons/ · formats: https://docs.cvat.ai/docs/dataset_management/formats/
* Soukupová & Čech 2016 (EAR): https://cmp.felk.cvut.cz/ftp/articles/cech/Soukupova-CVWW-2016.pdf · PERCLOS review 2023: https://pmc.ncbi.nlm.nih.gov/articles/PMC10108649/
* Euro NCAP Safe Driving (chỉ để định hướng kịch bản, không phải ngưỡng của lab): https://www.euroncap.com/safe-driving/
* MediaPipe Face Landmarker (bonus E, chạy local): https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker
