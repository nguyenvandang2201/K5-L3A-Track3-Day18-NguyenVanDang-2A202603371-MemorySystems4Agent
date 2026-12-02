# Báo cáo cá nhân — Day18 Track3 · Memory Systems for AI Agent

## Thông tin và cách tái hiện

- **Họ và tên** Nguyễn Văn Đăng
- **MSSV** 2A202603371
- **Repo cá nhân** [Bản checkout Nguyễn Văn Đăng](https://github.com/nguyenvandang2201/K5-L3A-Track3-Day18-NguyenVanDang-2A202603371-MemorySystems4Agent)
- **Commit code đã chạy** `357fb66d7f8d688d5f41c7966e97a2a88585100c`
- **Môi trường kiểm chứng** Windows, Python 3.12.10, pytest 8.4.2, python-dotenv 1.0.1, tabulate 0.9.0. Kiểm tra ngày 02/12/2026.

Từ thư mục gốc, chạy bằng PowerShell. Benchmark dùng ngưỡng mặc định 600 token ước lượng và giữ 4 tin nhắn gần nhất khi nén.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r lab/config/requirements.txt
.\.venv\Scripts\python.exe -X utf8 lab/tools/check_frozen.py
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py --smoke -q
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py lab/tests/autograder -q
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py lab/tests/student -q
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py -q
.\.venv\Scripts\python.exe -X utf8 lab/src/benchmark.py
.\.venv\Scripts\python.exe -X utf8 lab/src/benchmark.py
```

## Thiết kế CP1–CP3

| Lớp nhớ | Phạm vi | Cách triển khai |
|---|---|---|
| Lịch sử hội thoại | Một cặp user và thread trong một instance | Baseline giữ toàn bộ lượt. Advanced giữ nguyên văn phần recent sau khi nén. Cả hai dùng khóa tạo từ cặp user và thread để hai user có thể dùng cùng nhãn thread. |
| Hồ sơ bền vững | Một user qua nhiều thread và instance | Advanced lưu các mục ổn định dưới dạng Markdown UTF-8, theo `state/profiles/<user>/User.md`. Mỗi lượt đọc hồ sơ từ đĩa. Cập nhật cùng mục ghi đè giá trị cũ và giữ các mục còn lại. |
| Compact memory | Một cặp user và thread trong một instance | So tổng token ước lượng của summary và tin nhắn với ngưỡng. Khi vượt ngưỡng và có tin nhắn cũ, gộp các dữ kiện vào summary hiện tại và giữ tối đa sáu trích đoạn ngắn. Counter tăng một lần cho mỗi lần nén thực tế. |

Estimator dùng chung chuẩn hóa NFC, gộp khoảng trắng và tính `ceil(số ký tự / 4)`. Chuỗi trống cho 0. `UserProfileStore` kiểm tra thành phần đường dẫn và mã hóa ID đặc biệt để tránh trùng do khác hoa thường trên Windows. Thao tác ghi dùng file tạm cùng thư mục rồi thay thế file đích. `edit_text` chỉ thay lần xuất hiện đầu tiên. [Memory store](../../lab/src/memory_store.py)

Advanced trích dữ kiện từ câu khẳng định tiếng Việt, cập nhật hồ sơ, ghi tin nhắn user vào thread, đo context, sinh câu trả lời, rồi mới ghi tin nhắn assistant và cộng bộ đếm. Khi truy xuất, dữ kiện mới nhất trong hồ sơ được ưu tiên nếu lịch sử hoặc summary còn giá trị cũ. Câu hỏi xác nhận, nơi đi họp và câu đùa được loại khỏi cập nhật. Ví dụ bộ Stress chốt **Đà Nẵng** và **MLOps engineer** dù hội thoại nhắc Huế, Hà Nội và product manager. [Baseline](../../lab/src/agent_baseline.py) · [Advanced](../../lab/src/agent_advanced.py)

## Hai bảng benchmark CP4

### Standard · 10 hội thoại, 101 lượt học, 14 câu recall

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2416 | 11251 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2556 | 19031 | 1.000 | 5.000 | 359 | 0 |

### Long-Context Stress · 1 hội thoại, 16 lượt học, 3 câu recall

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2574 | 21473 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2645 | 8492 | 1.000 | 5.000 | 420 | 7 |

Runner cấp cùng hội thoại theo cùng thứ tự cho hai agent. Sau mỗi hội thoại, mỗi câu recall được gửi ngay vào một thread mới. Hồ sơ của cùng user được giữ trong suite. Mỗi suite dùng thư mục tạm riêng và lần chạy sau khởi tạo lại toàn bộ agent. Hai lần chạy cho output giống hệt nhau khi đối chiếu byte. [Runner](../../lab/src/benchmark.py) · [Log benchmark](../../lab/results/benchmark.txt)

| Chỉ số | Cách tính |
|---|---|
| Agent tokens only | Cộng token ước lượng của user và assistant đúng một lần cho mỗi lượt, gồm cả recall. |
| Prompt tokens processed | Cộng context tại từng lượt. Baseline tính lịch sử thread và tin nhắn hiện tại. Advanced tính hồ sơ, summary và recent có tin nhắn hiện tại đúng một lần. |
| Cross-session recall | Chuẩn hóa câu trả lời và chuỗi kỳ vọng bằng NFC rồi casefold. Mỗi câu được 1 nếu khớp đủ, 0,5 nếu khớp một phần và 0 nếu thiếu hết hoặc danh sách kỳ vọng rỗng. Lấy trung bình các câu. |
| Response quality | Gọi k là số chuỗi khớp và n là số chuỗi kỳ vọng. Với k = 0, điểm bằng 0. Với k > 0, điểm bằng 4 × k/n và cộng 1 nếu câu trả lời dài tối đa 80 token ước lượng. Lấy trung bình trên các câu recall. |
| Memory growth (bytes) | Cộng kích thước UTF-8 cuối suite trừ đầu suite cho tất cả user. |
| Compactions | Cộng số lần nén của mọi thread học và recall trong suite. |

`expected_contains` chỉ được sử dụng sau khi agent trả lời để chấm điểm. [Hợp đồng phép đo](../../docs/contracts.md)

## Phân tích và test CP5

- **Nhớ qua instance mới.** Advanced trả lời đủ 14/14 câu Standard và 3/3 câu Stress. Test cá nhân tạo instance mới với cùng `state_dir` rồi đọc lại hồ sơ của Trà My trong thread mới. Hai user dùng cùng nhãn thread vẫn có lịch sử và hồ sơ riêng. Baseline chỉ nhớ được trong thread đã học.
- **Lượt ngắn.** Advanced xử lý thêm 7.780 token prompt ước lượng, tăng 69,15% so với Baseline. Standard không kích hoạt nén với ngưỡng mặc định. Hồ sơ được đưa vào ngữ cảnh nhiều lần, kể cả các lượt recall, và tăng 359 byte.
- **Lượt dài.** Advanced giảm 12.981 token prompt ước lượng, tương đương 60,45%, sau 7 lần nén. Token hội thoại tăng 71 do đáp án recall dài hơn. Hai đại lượng phản ánh lượng tin nhắn sinh ra và lượng context xử lý ở từng lượt. Hồ sơ tăng 420 byte trong suite này.
- **Giới hạn.** Bộ trích xuất theo mẫu có thể bỏ sót cách nói mới hoặc hiểu sai lời kể gián tiếp. Summary giữ dữ kiện đã nhận diện và giới hạn trích đoạn nên có thể mất chi tiết kỹ thuật. Dữ kiện sai trong hồ sơ có thể tồn tại đến khi được đính chính. Điểm so chuỗi có thể cao nếu câu trả lời chứa cả dữ kiện mới lẫn dữ kiện cũ. Quality 5,000 phản ánh mức phủ chuỗi và độ dài trên bộ thử offline. Token được ước lượng từ văn bản.
- **Kiểm tra thêm C6.** Bản sửa nhận câu đính chính có vế sau lược chủ ngữ, ví dụ “Mình không còn sống ở Pleiku nữa mà đang sống ở Buôn Ma Thuột.” Bộ lọc bỏ qua câu hỏi thiếu dấu hỏi, địa điểm đi họp hoặc dự hội thảo, lời trích dẫn và câu đùa kể cả khi dấu hiệu đùa nằm ở câu ngay sau. Các ca kiểm tra đối chiếu cả nội dung `User.md` và câu trả lời sau khi tạo instance mới. Autograder và benchmark đã được chạy lại.

| Test cá nhân | Điều kiện kiểm chứng |
|---|---|
| Đọc, ghi, sửa hồ sơ | Một lần thay thế, chính xác byte UTF-8 và xuống dòng CRLF, phân biệt ID chỉ khác hoa thường, từ chối đường dẫn thoát thư mục. |
| Nén lịch sử | Nén nhiều lần, giữ tên đã nói từ đầu, giữ đúng recent, summary ngắn hơn phần cũ và thread khác độc lập. |
| Recall qua phiên | Baseline nhớ cùng thread, Advanced đọc lại khi tạo instance mới và tách user trùng nhãn thread. Ca ngoài dataset chuyển từ Pleiku sang Buôn Ma Thuột, đổi nghề và kiểm tra dữ kiện cũ hay nhiễu không còn trong câu trả lời hoặc hồ sơ. |
| Đính chính và nhiễu | 16 ca tham số hóa kiểm tra hồ sơ trên đĩa và câu trả lời từ instance mới, gồm các ca khẳng định hợp lệ như “Mình làm kỹ sư hàng không.” |
| Prompt load | So tổng prompt trên cùng luồng dài. Kiểm tra chính xác phép cộng profile, summary và recent, gồm tin nhắn hiện tại đúng một lần. |

Kết quả trên commit đã nêu gồm 39/39 hash khớp, 20 test hạ tầng đạt, 27 test autograder đạt và 20 ca test cá nhân đạt, tổng cộng 67/67. [Test cá nhân](../../lab/tests/student/test_agents.py) · [Log autograder](../../lab/results/pytest-core.txt) · [Log test cá nhân](../../lab/results/pytest-student.txt)

## Bonus và tự đánh giá

| Tiêu chí | Tự đối chiếu | Bằng chứng |
|---|---:|---|
| C1 Estimator | 5/5 | Hàm dùng chung và test đầu vào trống, Unicode. |
| C2 Hồ sơ | 10/10 | CRUD, lọc đường dẫn, kiểm tra byte và tách user. |
| C3 Compact | 15/15 | Nén nhiều lần giữ fact và recent, giảm prompt ở Stress. |
| C4 Baseline | 10/10 | Nhớ cùng thread và kiểm chứng counter. |
| C5 Persistent recall | 15/15 | Test tạo instance mới và so prompt chính xác. |
| C6 Correction, nhiễu, user | 10/10 | Kiểm tra tách user, cập nhật fact và bỏ qua nhiễu bằng các ca ngoài dataset có đọc lại hồ sơ và recall sau khi tạo instance mới. |
| C7 Chỉ số | 10/10 | Sáu cột và công thức phía trên. |
| C8 Giao thức | 10/10 | Test spy của autograder và hai lần chạy lặp lại. |
| C9 Test cá nhân | 5/5 | Bốn ca có assertion hành vi. |
| C10 Báo cáo và bằng chứng | 10/10 | Báo cáo, ba log và commit tái hiện. |
| **Bắt buộc** | **100/100** | **Tự đối chiếu theo rubric. Điểm chính thức do TA chấm.** |

**Bonus 0/10.** Phạm vi triển khai là phần offline bắt buộc. [Rubric](../../docs/RUBRIC.md)

## AI, tài liệu tham khảo và khó khăn

Codex hỗ trợ đọc đề, đề xuất và triển khai code, viết các ca test, chạy kiểm chứng, phân tích benchmark và soạn báo cáo. Ở lần kiểm tra lại C6, Codex tái hiện lỗi ngoài dataset, cập nhật bộ trích xuất và bổ sung test hồi quy. Các con số lấy từ output chạy thật. Sinh viên cần tự chạy lại, kiểm tra các ca ngoài dataset và chuẩn bị giải thích vì sao chọn tách hồ sơ khỏi summary, cách xác định một lần nén và cách phân biệt hai bộ đếm token. [Quy định sử dụng AI](../../docs/RULES.md)

Nguồn tham khảo gồm yêu cầu checkpoint, hợp đồng phép đo và helper tiếng Việt do đề cấp. Phần khó là câu có nhiều thông tin cùng lúc, nhất là khi từ khóa về nghề hoặc địa điểm xuất hiện trong câu hỏi hoặc khi nhắc lại thông tin cũ. Ca test ở trên kiểm tra cả giá trị đúng và giá trị cần loại để phát hiện lỗi mà điểm recall theo chuỗi có thể bỏ sót. [Checkpoint](../../docs/CHECKPOINTS.md) · [Hợp đồng](../../docs/contracts.md) · [Helper tiếng Việt](../../lab/src/vi_text.py)
