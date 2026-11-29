# goodNstay Staging API — Tested Endpoints & Jira Deduplication Index

> **Mục đích:** Bảng mục lục gọn để đối chiếu **chống trùng ticket Jira & phạm vi endpoint đã kiểm thử** khi mở phiên QA API mới trên Staging (`https://services.stag.goodnstay.com`).
> **Quy tắc sử dụng:** Đọc file này (và kiểm tra `GET /rest/agile/1.0/board/135/issue`) thay vì mở hàng loạt file `BUG-API-*.json` hay báo cáo đợt cũ trong phiên test API. Cập nhật thêm dòng mới ngay sau mỗi đợt đồng bộ Jira + `API_BUGS`.

---

## 1. Danh sách 12 Ticket API Đã Đăng trên Jira Board `#135` (`API_BUGS` Rows 11–22)

| Bug ID | Jira Key | Method | Endpoint (Staging) | Phạm vi kiểm tra (Single-Variable Delta) | Mức độ | Trạng thái QA / Jira |
| :---: | :---: | :---: | :--- | :--- | :---: | :--- |
| `BUG-API-01` | `OP-1947` | `POST` | `/api/traveler/request-bids` | Boundary `data.roomCount = -1` (vượt chốt chặn kiểm tra số phòng) | `CRITICAL` (`S1`/`P0`) | `FAIL` · Confirmed Bug |
| `BUG-API-02` | `OP-1948` | `GET` | `/api/ticket-supports` | Gọi không kèm header `Authorization` (trả `200 OK` công khai) | `CRITICAL` (`S1`/`P1`) | `FAIL` · Confirmed Bug |
| `BUG-API-03` | `OP-1949` | `PUT` | `/api/traveler/update-profile` | Truyền `dob = "not-a-valid-date"` (trả `HTTP 500` thay vì `4xx`) | `HIGH` (`S2`/`P1`) | `FAIL` · Confirmed Bug |
| `BUG-API-04` | `OP-1950` | `PUT` | `/api/traveler/request-bids/:id/staying-information` | Truyền `stayingGuests[0].email = "invalid-email-format"` (`200 OK`) | `HIGH` (`S2`/`P1`) | `FAIL` · Confirmed Bug |
| `BUG-API-05` | `OP-1951` | `POST` | `/api/translations/room-description` | Gọi không kèm header `Authorization` (gọi dịch vụ dịch thuật `200 OK`) | `MEDIUM` (`S3`/`P2`) | `BLOCKED` · Needs Verification |
| `BUG-API-06` | `OP-1952` | `GET` | `/api/traveler/login-records` | Tham số phân trang `page = -1` tự ép về `page = 1` (`200 OK`) | `MEDIUM` (`S3`/`P2`) | `BLOCKED` · Needs Verification |
| `BUG-API-07` | `OP-1959` | `POST` | `/api/traveler/request-bids` | Payload hợp lệ chuẩn — kiểm tra DTO Allowlist trên `data.customerRequest.user` | `CRITICAL` (`S1`/`P0`) | `FAIL` · Confirmed Bug |
| `BUG-API-08` | `OP-1960` | `GET` | `/api/customer-requests` | Kiểm tra vòng đời phiên sau `POST /api/traveler/logout` (vẫn trả `200 OK`) | `CRITICAL` (`S1`/`P0`) | `FAIL` · Confirmed Bug |
| `BUG-API-09` | `OP-1961` | `POST` | `/api/v1/notifications/mark-all-read` | Kiểm tra vòng đời phiên sau `POST /api/traveler/logout` (vẫn ghi `200 OK`) | `CRITICAL` (`S1`/`P0`) | `FAIL` · Confirmed Bug |
| `BUG-API-10` | `OP-1962` | `POST` | `/api/traveler/request-bids` | Nghịch đảo ngày lưu trú (`checkOutDate < checkInDate`, trả `200 OK`) | `HIGH` (`S2`/`P1`) | `FAIL` · Confirmed Bug |
| `BUG-API-11` | `OP-1963` | `GET` | `/api/v1/notifications` | Header `Origin` ngoài danh sách cho phép gây lỗi máy chủ `HTTP 500` | `HIGH` (`S2`/`P1`) | `FAIL` · Confirmed Bug |
| `BUG-API-12` | `OP-1964` | `POST` | `/api/translations/stay-location-pin` | Gọi không kèm header `Authorization` (gọi dịch vụ định vị `200 OK`) | `MEDIUM` (`S3`/`P2`) | `BLOCKED` · Needs Verification |

---

## 2. Các Case Đã Thực Thi Đạt / Chưa Có Lỗi (`NOT VERIFIED` chờ Backend Commit SHA)

| Test Case ID | Suite | Method | Endpoint (Staging) | Phạm vi kiểm tra | Trạng thái |
| :---: | :--- | :---: | :--- | :--- | :---: |
| `STAG-API-001` | Batch 1 (`19-11-2026`) | `PUT` | `/api/traveler/update-profile` | Baseline valid update + `GET /api/traveler/me` readback | `NOT VERIFIED` |
| `STAG-API-002` | Batch 1 (`19-11-2026`) | `POST` | `/api/traveler/logout` | Thu hồi phiên trên `/api/traveler/me` sau khi đăng xuất | `NOT VERIFIED` |
| `STAG-API-003` | Batch 1 (`19-11-2026`) | `GET` | `/api/v1/notifications?limit=-5` | Từ chối tham số `limit = -5` bằng `400 VALIDATION_FAILED` | `NOT VERIFIED` |
| `STAG-API-004` | Batch 1 (`19-11-2026`) | `PUT` | `/api/traveler/update-profile` | Từ chối `gender` sai enum, không làm thay đổi bản ghi | `NOT VERIFIED` |
| `STAG-API-201` | Batch 2 (`19-11-2026`) | `POST` | `/api/v1/device-tokens` | Từ chối request không kèm `Authorization` (`401`) | `NOT VERIFIED` |
| `STAG-API-202` | Batch 2 (`19-11-2026`) | `POST` | `/api/v1/device-tokens` | Từ chối `platform` sai enum với lỗi field có cấu trúc | `NOT VERIFIED` |

---

## 3. Các Bộ Kịch Bản Chuẩn Đang Chờ Contract / Tài Khoản Thứ 2 (`BLOCKED`)

| Bộ Suite | Số lượng Case | Đường dẫn | Lý do `BLOCKED` hiện tại |
| :--- | :---: | :--- | :--- |
| `OP-1593` Registration V2 (`REGV2-API-001`..`010`) | 10 | `API Test/op1593_regv2_suite/op1593_regv2_test_suite.json` | Chờ OpenAPI STAGING, Error Registry & đường dẫn chính thức từ Gateway/Partner BE |
| Staging Contract Smoke Suite (`OWASP-SEC-001`..`008`) | 8 | `API Test/stag_owasp_security_smoke_suite/stag_owasp_security_smoke_test_suite.json` | Chờ OpenAPI STAGING, Commit SHA BE & tài khoản QA thứ 2 / Admin Reviewer token |

---

## 4. Nhóm Endpoint Staging Chưa Phủ Hoặc Mới Phủ Một Phần (Gợi Ý Đợt Kế Tiếp)

> Chỉ kiểm thử khi đã có **hợp đồng tĩnh** (OpenAPI / Swagger / Postman gốc từ BE lưu trong `API Test/contracts/`), không cào JS bundle từ web live trong phiên chat AI.

- `GET /api/traveler/me` (chủ yếu mới dùng làm readback)
- Luồng **Booking Receipts / History Completed** (chưa có contract tĩnh trong `API Test/contracts/`)
- Luồng **Messaging / Chat** (chưa có contract tĩnh trong `API Test/contracts/`)
- Luồng **Rating / Review** (chưa có contract tĩnh trong `API Test/contracts/`)
- Luồng **Login Devices Management** (chưa có contract tĩnh trong `API Test/contracts/`)
- Luồng **Partner Registration V2 (`OP-1593`)** (đã có 10 case sẵn sàng, đang chờ OpenAPI STAGING)
