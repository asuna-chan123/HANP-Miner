# Tái lập thực nghiệm HANP-Miner Top-k PAU

Bộ kết quả dùng mã Top-k AU chụp từ thư mục HANP-Miner trong workspace và biên dịch riêng. SHA-256 của mã nguồn và tệp chạy được lưu trong [metadata](logs/metadata.json). Các log benchmark cũ của kho mã được giữ riêng với các phép đo này.

## Đọc kết quả

| Tệp | Nội dung |
| --- | --- |
| [Báo cáo Word](Bao-cao-thuc-nghiem-HANP-Miner.docx) | Phương pháp, chứng minh, độ đúng, thời gian, RAM, độ nhạy và giới hạn |
| [So sánh cận H và wmax](so-sanh-h-wmax.csv) | Một dòng cho mỗi cấu hình chính với số đo của cả hai cận |
| [Bảng tổng hợp CSV](bang-ket-qua.csv) | Trung vị, IQR và bộ đếm theo từng cấu hình |
| [Log từng lượt](logs/runs.jsonl) | Một dòng JSON mỗi lượt khởi động hoặc đo. Có trạng thái, các chỉ số và chữ ký của toàn bộ danh sách Top-k |
| [Kết quả từng cấu hình](logs/cases.jsonl) | Tham số, chữ ký, danh sách mẫu có thứ hạng, thống kê và chẩn đoán. Hàng dùng lại số liệu có trường **reused_from** |
| [Manifest dữ liệu](data/manifest.json) | Số chuỗi, độ dài, số vị trí, tần suất, ánh xạ ký hiệu, seed, trọng số và SHA-256 |
| [Bộ vét cạn từ kho mã](scratch/topk_au_exhaustive_verification.json) | Kết quả đối chứng đếm support và xếp hạng PAU có sẵn trong kho mã |
| [Đối chứng luồng cực đại](logs/flow-verification.json) | Ca kiểm tra bổ sung, bất đẳng thức cận từng nhánh, ca biên số học và kết quả thực tế |
| [Đối chiếu HANP-Miner gốc](logs/original-crosscheck.json) | Tập mẫu qua ngưỡng nguyên, cấu hình tương thích và các sửa đổi phục vụ biên dịch |
| [Chẩn đoán lỗi biên gap bản gốc](logs/original-gap-diagnostic.json) | So kết quả trước và sau khi chặn chỉ số vị trí con vượt chiều dài chuỗi trên bản sao |
| [Đối chiếu TNOSP](logs/tnosp-equal-weights.json) | Danh sách Top-k của TNOSP và HANP-Miner khi mọi trọng số bằng 1 |

## Chạy lại

Cần Windows, GCC hỗ trợ **unsigned __int128**, Python 3.10 trở lên và kho **Pattern-Mining/HANP-Miner** nằm cùng thư mục cha với thư mục chạy. Tạo bản sao thư mục kết quả cùng cấp để giữ số đo gốc. Dùng thư mục log trống trong bản sao nếu biên dịch lại hoặc thay đổi số lượt đo. Hai mô-đun để tạo báo cáo Word và biểu đồ là **python-docx** và **Pillow**.

Từ thư mục bản sao, chạy các lệnh PowerShell sau.

~~~powershell
$env:CXX = 'C:\msys64\ucrt64\bin\g++.exe'
& $env:CXX -std=c++17 -O2 -DNDEBUG -static build/HANP-Miner-TopK-AU.cpp -o build/hanp-topk.exe -lpsapi
& $env:CXX -std=c++17 -O2 -DNDEBUG -static ../Pattern-Mining/HANP-Miner/C++/HANP-Miner-Fast-TNOSP-LowRAM.cpp -o build/tnosp-lowram.exe -lpsapi
python run_benchmark.py --prepare-only
python run_existing_oracle.py
python run_benchmark.py --scope all --repeats 5
python verify_flow.py
python crosscheck_original.py
python check_original_gap.py
python crosscheck_tnosp_equal.py
python build_report.py
~~~

Có thể tách ma trận chính và các nhóm bổ sung bằng **--scope core** và **--scope secondary** với cùng số lượt đo. Script đọc manifest nếu đã có. Tạo thư mục **data** mới để sinh lại dữ liệu từ nguồn và đối chiếu SHA-256. Script chỉ tiếp tục log cũ khi SHA-256 mã, SHA-256 bản chạy và số lượt đo khớp metadata. Dùng một tiến trình benchmark tại một thời điểm.

## Quy ước đo và đọc số liệu

- Cặp **wmax** và **h** dùng cùng bản thực thi. Chế độ **h** có thêm dừng sinh ứng viên quá H.
- Mỗi cấu hình chạy một lượt khởi động rồi năm lượt đo. Thứ tự các biến thể luân phiên. Mỗi lượt dùng một tiến trình mới.
- Tỷ số **wmax/H** lấy trung vị thời gian nội bộ wmax chia trung vị của H. Mốc 0,95–1,05× mô tả vùng chênh lệch nhỏ. Cột IQR là Q3 trừ Q1.
- RAM đỉnh là **Peak Working Set**, tính theo MiB. Trường **over_ram** đánh dấu phép đo vượt 4.096 MiB theo giá trị tiến trình trả về. Giới hạn thời gian 180 giây được thực thi ở phía runner.
- Giữ riêng lượt bật **--detail-timers** và **--bound-stats**. Các lượt này giúp giải thích chi phí của từng bước mà không thay đổi trung vị của phép đo chính.
- Cột **weight_label** được thể hiện qua mã cấu hình. Trọng số cụ thể lưu trong từng dòng **cases.jsonl**. Dataset SPMF đã chuyển thành chuỗi ký hiệu, với trọng số gán mới và độ dài giữ nguyên trong những dòng lấy mẫu.
- Phép đối chiếu HANP-Miner gốc kiểm tra tập mẫu qua ngưỡng nguyên. Khi biên dịch GCC mới, script thêm khai báo biến vòng lặp ở hai vị trí trong bản sao. Hai bản chạy theo ngưỡng và đối chứng luồng cực đại đều sử dụng cùng trọng số và gap cho ca đó.


