# HANP-Miner Visualization Tool (`webapp`)

Giao diện trực quan hóa React + TypeScript + FastAPI cho thuật toán **HANP-Miner** (Top-K High Average-Utility Nonoverlapping Sequential Pattern Mining) chạy trên Windows.

## Cấu trúc chính

- `../C++/HANP-Miner-TopK-AU.cpp`: Bộ khai phá Top-K AU (hỗ trợ các chế độ `dfom_full`, `dfom_bound`, `dfom_idx`, `dfom_seq`, `netgap`), xuất kết quả `--json` và chế độ xuất vết Nettree `--trace` từ NETGAP.
- `../C++/HANP-Miner.cpp`: Thuật toán HANP-Miner gốc theo ngưỡng `minsup`.
- `backend/`: Máy chủ FastAPI gọi trực tiếp file `.exe` C++ và chuẩn hóa đầu ra thành JSON.
- `frontend/`: Ứng dụng React + TypeScript + Vite gồm bảng Top-K, vùng xem chuỗi phóng to/thu nhỏ, đồ thị Nettree tương tác và phân tích benchmark CSV.

---

## 1. Build chương trình C++ trên Windows

Yêu cầu `g++` (MSYS2 / MinGW-w64 hỗ trợ C++17):

```powershell
cd c:\NCKH\Pattern-Mining\HANP-Miner\C++
g++ -std=c++17 -O2 -DNDEBUG -static HANP-Miner-TopK-AU.cpp -o HANP-Miner-TopK-AU.exe -lpsapi
```

> Lưu ý: Backend (`hanp_runner.py`) cũng tự kiểm tra và biên dịch lại `HANP-Miner-TopK-AU.exe` nếu thiếu hoặc mã nguồn `.cpp` mới hơn `.exe`.

### Bản đối chứng HANP-Miner

`../C++/HANP-Miner.cpp` và `../Python/HANP_Miner.py` khớp từng byte với mã của tác giả trong `wuc567/Pattern-Mining` tại commit `e39c27efc0bb3615c58160896d137f40741093f4`.

Backend chạy `../C++/HANP-Miner.exe` đã lưu trong repo làm bản đối chứng. Đây là bản dựng của dự án có chỉnh sửa tương thích trình biên dịch. Với GCC hiện tại, mã upstream cần đưa khai báo biến `i` ra trước vòng lặp trong một bản sao để biên dịch. Bản `.exe` dùng cho đối chứng có SHA-256 `70024ad8ade261f6c5e704a7d27eabbe939376d5bd33cff58bd6ba1250930e00`.

### Kiểm tra nhanh CLI JSON & NETGAP Trace

```powershell
.\HANP-Miner-TopK-AU.exe ..\DataSet\DNA1.txt 0 3 10 dfom_full --util dna --json
.\HANP-Miner-TopK-AU.exe ..\DataSet\baby.txt 0 2 1 --util sales --trace ca --seq 0 --max-nodes 250
```

---

## 2. Chạy Backend FastAPI

```powershell
cd c:\NCKH\Pattern-Mining\HANP-Miner\webapp\backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

API docs Swagger có tại: `http://127.0.0.1:8000/docs`.

Các endpoint chính:
- `GET /api/health`: Kiểm tra trạng thái backend và file `.exe`.
- `GET /api/datasets`: Liệt kê dữ liệu mẫu trong `DataSet/` và tệp đã tải lên.
- `POST /api/upload`: Tải tệp chuỗi `.txt`.
- `POST /api/mine`: Chạy Top-K HANP-Miner và trả JSON chuẩn hóa (`rank`, `motif`, `au`, `support`, `length`, `config`, `summary`).
- `POST /api/trace`: Chạy vết NETGAP cho `(motif, seq_index)` trả về nút, cạnh Nettree (có giới hạn `max_nodes`), các lần xuất hiện và gap giữa các vị trí.
- `GET /api/benchmark/default` & `POST /api/benchmark/upload`: Nạp và phân tích CSV benchmark.

---

## 3. Chạy Frontend React + TypeScript (Vite)

Mở terminal thứ hai:

```powershell
cd c:\NCKH\Pattern-Mining\HANP-Miner\webapp\frontend
npm install
npm run dev
```

Mở trình duyệt tại `http://127.0.0.1:5173`. Vite đã cấu hình proxy `/api` sang `http://127.0.0.1:8000`.

Để build bản tĩnh kiểm tra TypeScript:

```powershell
npm run build
```
