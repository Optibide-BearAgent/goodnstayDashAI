# Static API Contracts Directory (`API Test/contracts/`)

Đặt các tài liệu hợp đồng API tĩnh do Backend / Frontend cung cấp tại thư mục này (ví dụ: `staging-openapi.json`, `traveler-endpoints.json`, hoặc Postman Collection gốc của team BE).

## Nguyên tắc bắt buộc
1. **Không cào JS bundle live trong phiên chat AI:** Khi bắt đầu một đợt test API mới, agent đọc trực tiếp các file contract tĩnh trong thư mục này kết hợp với `API Test/tested_endpoints_index.md` để lập kế hoạch kiểm thử.
2. **Không chứa dữ liệu thật / secret:** Mọi file đặt trong thư mục này phải ẩn sạch token, mật khẩu và thông tin định danh cá nhân (PII) trước khi commit.
3. **Thiếu contract → `BLOCKED`:** Nếu endpoint chưa có tài liệu OpenAPI / Error Registry trong thư mục này hoặc trên Confluence, giữ `<CHECK_OPENAPI>` / `<CHECK_ERROR_REGISTRY>` theo đúng QA Guide.
