# RUBRIC – Lecture 08 – Distributed Gossip & Quorum KV Store Simulator

- Ngôn ngữ đề yêu cầu: Python, Java, or Go (TCP/UDP Sockets). Bài này dùng Python.
- Sản phẩm phải nộp: Replica & proxy code, anti-entropy convergence & tombstone trace logs, design report.
- Bằng chứng: `client.py` (proxy), `node.py`, `store.py` · `logs/convergence_tombstone_trace.log` · `DESIGN_REPORT.md`
- Thang điểm: tối đa **10** (trọng số %, mỗi 10% = 1 điểm).

## 1. Tiêu chí (nguyên văn đề midterm)

| Tiêu chí | Trọng số | Điểm tối đa |
|---|---|---|
| Gifford Quorum Voting Implementation (35%): Configurable NR/NW thresholds and highest-version read resolution. | 35% | 3.5 |
| Anti-Entropy Sync Logic (30%): Periodic 2-second Push-Pull gossip synchronization between random peers. | 30% | 3 |
| Tombstone Handling (25%): Death Certificates (is_tombstone) for reliable distributed key deletions. | 25% | 2.5 |
| Documentation (10%): Clear code comments and architectural summary of convergence behavior. | 10% | 1 |

## 2. Chấm tự động

```
python3 verify.py      # Windows: py verify.py
```

Cần Python 3.10+, không cần cài thư viện. Kết quả in PASS/FAIL, `TỔNG ĐIỂM x/10` và ghi `verify_result.json`. Exit code 0 khi đạt 10/10, ngược lại 1. Lần chạy ghi thêm `logs/verify_*.log`.
`verify.py` độc lập với `grade.py` (bộ kiểm tra cũ, thang 100).

## 3. Phiếu chấm chi tiết (dùng được cho chấm tay)

Mỗi dòng đúng bằng một kiểm tra trong `verify.py`; đạt thì cho đủ điểm, không đạt thì 0.

### A. Gifford Quorum Voting

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| NR/NW cấu hình được (1/5, 3/3, 2/4); cấu hình sai luật bị từ chối | 1.25 |  |
| Đọc trả bản có version cao nhất | 1 |  |
| Hai ghi đồng thời không mất ghi đã ACK | 0.5 |  |
| Chịu lỗi N-NW = 2: chết 2 vẫn ghi, chết 3 bị từ chối | 0.75 |  |
| **Cộng** | **3.5** |  |

**Cách chấm tay:** Chạy 5 replica `python3 main.py --replica k`, rồi `python3 main.py --put a 1 --nr 3 --nw 3`, `--get a`; thử `--nr 2 --nw 3`.
**Cần thấy:** Cấu hình hợp lệ chạy được; cấu hình sai luật bị từ chối; đọc trả bản version cao nhất.

### B. Anti-Entropy Sync Logic

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Replica lỡ quorum hội tụ nhờ gossip chu kỳ 2 s | 2 |  |
| Trace Push-Pull giữa các peer ngẫu nhiên trong demo | 0.5 |  |
| Chu kỳ gossip mặc định đúng 2 giây | 0.5 |  |
| **Cộng** | **3** |  |

**Cách chấm tay:** `python3 main.py --demo`, đọc `node._gossip_loop`.
**Cần thấy:** Peer chọn ngẫu nhiên mỗi 2 giây; S4, S5 (stale) được cập nhật.

### C. Tombstone Handling

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Xóa bằng tombstone lan đủ 5 node và không hồi sinh | 2 |  |
| Trace tombstone hội tụ trong demo | 0.5 |  |
| **Cộng** | **2.5** |  |

**Cách chấm tay:** Trong demo hoặc `python3 main.py --delete a`, đợi vài giây rồi `--get a`.
**Cần thấy:** Tombstone tới cả 5 nút; khóa không sống lại.

### D. Documentation

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| DESIGN_REPORT.md tóm tắt kiến trúc và hành vi hội tụ | 0.4 |  |
| Mã nguồn có docstring/chú thích ở các module chính | 0.3 |  |
| Deliverable: logs/convergence_tombstone_trace.log đã nộp | 0.3 |  |
| **Cộng** | **1** |  |

**Cách chấm tay:** Đọc docstring/chú thích và `DESIGN_REPORT.md` mục 5.
**Cần thấy:** Nêu được tính hội tụ và các giới hạn.

**TỔNG: ____ / 10**

## 4. Phần máy không chấm được
Với báo cáo và tài liệu, `verify.py` chỉ kiểm file có tồn tại, đủ độ dài và có các từ khóa. Nội dung đúng và rõ hay không phải do người đọc đánh giá. Các kiểm tra chức năng chỉ bao phủ những kịch bản liệt kê ở trên, không chứng minh mã đúng trong mọi trường hợp.
