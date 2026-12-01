# Hướng Dẫn Kết Nối & Chuyển Đổi GA4 + Google Cloud BigQuery Sang Tài Khoản Công Ty (Tiếng Việt)

> **Phiên bản**: `v1.0` · **Đối tượng đọc**: CTO, Ban Lãnh Đạo Kỹ Thuật, DevOps / Quản trị GCP, Quản trị GA4 và AI Coding Agents tự động  
> **Bản Tiếng Anh tương đương 1-1**: [`GA4_BigQuery_Company_Connection_Guide_EN.md`](./GA4_BigQuery_Company_Connection_Guide_EN.md)  
> **AI Agent Skill tái sử dụng**: [`../skill/SKILL.md`](../skill/SKILL.md) *(cài vào `.agents/skills/` bằng 1 lệnh: `bash ga4-bigquery-company-connect/skill/install_skill.sh`)*  
> **Nguyên tắc cốt lõi**: **Không cần sửa 1 dòng code nào** để chuyển từ POC cá nhân (`aevo-512307` / Minh) sang **bất kỳ tài khoản Google Workspace / GCP Organization & GA4 Property nào của công ty**. Mọi bước đều gắn nhãn rõ **`[TỰ ĐỘNG — AUTO]`**, **`[CỔNG DUYỆT — APPROVAL GATE]`**, hoặc **`[THỦ CÔNG — MANUAL]`**.

---

## 0. Tóm Tắt Điều Hành Trong 1 Phút (Cho CTO & AI Agent)

Ở giai đoạn POC ban đầu, toàn bộ stack phân tích (`dashboard/bigquery-bff` `:4000`, `dashboard/dashboard` `:5182`, và `analytics-notebooks/`) đang kết nối vào dự án Google Cloud cá nhân của Minh (`aevo-512307`, vùng `US`) với bộ dataset giả lập (`gns_sim_ga4`, `gns_sim_oltp`).

Toàn bộ mã nguồn đã được tham số hóa để **mọi mã dự án GCP, vùng địa lý BigQuery, tên dataset, cửa sổ ngày động, danh sách tên miền CORS và mã GA4 đều đọc 100% từ cấu hình môi trường (`.env`)**. Việc chuyển sang tài khoản Google của công ty hiện chỉ gồm 3 phần rành mạch:

1. **~10 phút thao tác trình duyệt bắt buộc làm thủ công (`[MANUAL]`)**: Đăng nhập tài khoản Google công ty, xác nhận Billing & khóa cứng Region BigQuery, đăng nhập OAuth CLI và bấm **Link** trong GA4 Admin → BigQuery Links *(có sẵn Wizard Bash tương tác mở sẵn từng URL và hướng dẫn bấm từng nút)*.
2. **1 bước duyệt bảo mật (`[APPROVAL GATE]`)**: CTO / Quản trị GCP xem trước và chạy 1 file script IAM đặc quyền tối thiểu do Agent sinh tự động (tạo 3 Service Account tách quyền, **tuyệt đối không tải file JSON key tĩnh**).
3. **100% Tự động hóa (`[AUTO]`)**: AI Agent (hoặc kỹ sư chạy `company_gcp_migrate.py`) tự sinh SQL Silver/Gold theo tham số, tự tạo dataset/marts (chọn **Chế độ A — Dữ liệu thật Công ty** hoặc **Chế độ B — Dựng Sandbox Demo trong 5 phút trên GCP công ty**), tự ghi các file `.env` (`chmod 600`) và tự chạy bộ kiểm định cuối cùng.

---

## 1. Bảng Ánh Xạ: Hiện Trạng Cá Nhân (Minh) → Đích Tài Khoản Công Ty

Toàn bộ điểm chạm từng gắn với tài khoản cá nhân của Minh và cấu hình thay thế tương ứng cho công ty:

| Tầng / Thành phần | Hiện trạng POC cá nhân (Cần thay thế) | Đích Tài khoản Công ty (Không cần sửa code) | Biến cấu hình điều khiển |
| :--- | :--- | :--- | :--- |
| **Danh tính Google** | Tài khoản Google cá nhân của Minh (`@gmail.com`) | Google Workspace / Cloud Identity công ty (`cto@<cong-ty>`, nhóm DevOps) | Hồ sơ `gcloud` cô lập (`company-analytics`) |
| **Mã dự án GCP** | `aevo-512307` | `<COMPANY_GCP_PROJECT_ID>` *(khuyến nghị tách riêng `*-stag` & `*-prod`)* | `GCP_PROJECT_ID` trong `.env` / Cloud Run |
| **Vùng BigQuery** | `US` *(mặc định POC cho BigQuery MCP)* | `<BQ_LOCATION>` (`asia-southeast1` Singapore, `asia-northeast3` Seoul, hoặc `US`) — **KHÔNG ĐỔI ĐƯỢC SAU KHI TẠO** | `BQ_LOCATION` *(phải khớp 100% GA4 Export!)* |
| **Dataset GA4 thô** | `gns_sim_ga4` (30 bảng JSONL giả lập) | `analytics_<GA4_PROPERTY_ID>` (GA4 BigQuery Export chuẩn `events_*` + `events_intraday_*`) | `BQ_DATASET_GA4` |
| **Dataset OLTP + RBAC** | `gns_sim_oltp` (4 bảng JSONL giả lập) | `<BQ_DATASET_OLTP>` (vd: `gns_oltp_replica` đồng bộ qua Datastream CDC / Storage Write API) | `BQ_DATASET_OLTP` |
| **Dataset Gold Marts** | `gns_analytics_mart` (khung ngày cố định `2026-10-08..11-06`) | `<BQ_DATASET_MART>` (`gns_analytics_mart`) tự làm mới bằng **Scheduled Query cuốn chiếu 3 ngày** | `BQ_DATASET_MART` + `scheduled_incremental_marts.template.sql` |
| **Khung ngày BFF** | Cố định `2026-10-08` .. `2026-11-06` | Cuốn chiếu tự động theo ngày UTC hiện tại (`BQ_REFERENCE_END_DATE=auto`) | `BQ_REFERENCE_END_DATE` |
| **Cơ chế xác thực** | `gcloud auth application-default login` cá nhân | Local: ADC công ty / **SA Impersonation** · GCP Prod: **Attached SA** · AWS/CI: **Workload Identity Federation** | Không dùng file `.json` key tĩnh |
| **Thu thập GA4** | Chỉ dữ liệu sự kiện giả lập | GA4 Property công ty (`GA4_PROPERTY_ID`, `G-XXXXXXXXXX`, tùy chọn MP `GA4_MP_API_SECRET`) | `GA4_PROPERTY_ID`, `GA4_MEASUREMENT_ID`, Secret Manager |
| **Tunnel / CORS** | Tailscale cá nhân `*.tail6930d7.ts.net` | Tên miền công ty (`https://partner.stag.<cong-ty>`, `https://partner.<cong-ty>`) | `CORS_ALLOWED_ORIGINS`, `VIEWPORT_ALLOWED_ORIGINS` |
| **Khóa chi phí** | Khiên 6 lớp BFF (`25 MiB/query`, `500 MiB/24h`) | Khiên 6 lớp BFF **+** Cảnh báo ngân sách Billing (`50%/80%/100%`) **+** BigQuery Custom Quota | `.env` + GCP Console Billing |

---

## 2. Sơ Đồ Luồng Chuyển Đổi End-to-End (Phân Tách Rõ Tự Động vs. Thủ Công)

```mermaid
flowchart TB
    subgraph P0["Pha 0 · Kiểm Toán Tiền Chuyển Đổi [TỰ ĐỘNG - AUTO]"]
        A0["Agent / CLI chạy:\ncompany_gcp_migrate.py audit --json\nKiểm tra CLI, tài khoản gcloud, ADC, dấu vết cá nhân"]
    end

    subgraph P1["Pha 1 · Dự Án GCP Công Ty, Billing & IAM [THỦ CÔNG + CỔNG DUYỆT]"]
        M1["[THỦ CÔNG — CTO / Quản trị GCP]\n1. Đăng nhập tài khoản Google công ty\n2. Tạo/Chọn GCP Project + Gắn Billing Account\n3. Khóa cứng BQ_LOCATION (vd: asia-southeast1)\n4. Cài Cảnh báo Ngân sách Billing (50/80/100%)\n5. Chạy gcloud auth login --update-adc cô lập"]
        G1["[CỔNG DUYỆT — Agent Sinh Script, Admin Chạy]\ncompany_gcp_migrate.py generate-iam-plan\nBật APIs + Tạo 3 Service Account đặc quyền tối thiểu\n+ Gán IAM theo từng Dataset (0 file JSON key tĩnh)"]
        M1 --> G1
    end

    subgraph P2["Pha 2 · Tài Sản GA4 Công Ty & BigQuery Export [THỦ CÔNG -> AUTO Kiểm Tra]"]
        M2["[THỦ CÔNG — Quản trị GA4 trên Trình duyệt]\n1. Chọn/Tạo GA4 Property & Web Data Stream\n2. Copy GA4_PROPERTY_ID & G-XXXXXXXXXX\n3. Đổi Data Retention = 14 tháng\n4. Tùy chọn: Tạo MP api_secret (lưu Secret Manager)\n5. Admin -> BigQuery Links -> Link đúng BQ_LOCATION\n   (Bật Daily miễn phí <=1M/ngày + tùy chọn Streaming)"]
    end

    subgraph P3["Pha 3 · Dựng Kho BigQuery & SQL Marts [TỰ ĐỘNG - AUTO]"]
        A3["Agent / CLI chạy:\ncompany_gcp_migrate.py bootstrap-warehouse\n• Chế độ A (production): Đọc analytics_<id> + OLTP thật\n• Chế độ B (demo): Dựng Sandbox công ty trong 5 phút\n+ Sinh SQL Scheduled Query cuốn chiếu 3 ngày"]
    end

    subgraph P4["Pha 4 · Cắm Cấu Hình Ứng Dụng Không Sửa Code [TỰ ĐỘNG - AUTO]"]
        A4["Agent / CLI chạy:\ncompany_gcp_migrate.py configure-env --apply\nGhi tự động file .env (chmod 600) cho:\n• dashboard/bigquery-bff/.env\n• analytics-notebooks/.env\n• dashboard/dashboard/.env.local (tùy chọn)"]
    end

    subgraph P5["Pha 5 · Cổng Kiểm Định Tự Động Toàn Diện [TỰ ĐỘNG - AUTO]"]
        A5["Agent / CLI chạy:\ncompany_gcp_migrate.py verify\n• 0 dấu vết tài khoản cá nhân (aevo-512307)\n• Khớp Region dataset + bật partition filter\n• Kiểm tra nháp Dry-Run $0 (< 25 MiB)\n• /api/v1/health trả đúng Project Công ty\n• Tùy chọn test GA4 /debug/mp/collect = 0 lỗi"]
    end

    subgraph P6["Pha 6 · Ngắt Kết Nối Tài Khoản Cá Nhân [CỔNG DUYỆT + THỦ CÔNG]"]
        M6["[THỦ CÔNG / CỔNG DUYỆT]\nThu hồi ADC/gcloud cá nhân (revoke)\nCập nhật cấu hình MCP trên IDE\nXác nhận 0 traffic vào aevo-512307 trong 48h"]
    end

    A0 --> M1
    G1 --> M2
    M2 --> A3
    A3 --> A4
    A4 --> A5
    A5 -->|"100% ĐẠT (PASS)"| M6
```

---

## 3. Ma Trận Phân Định Trách Nhiệm: Tự Động (`[AUTO]`) vs. Thủ Công (`[MANUAL]`)

Bảng tra cứu nhanh để CTO và AI Agent biết chính xác **bước nào máy tự làm 100%**, **bước nào Agent chuẩn bị sẵn chờ người duyệt**, và **bước nào bắt buộc con người bấm trên trình duyệt**:

| Bước | Pha | Chế độ | Người thực hiện | Công cụ / URL / Lệnh chính xác | Kết quả / Điều kiện hoàn thành | Thời gian |
| :--- | :--- | :---: | :--- | :--- | :--- | :---: |
| **0.1** | Pha 0 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py audit --json` | Báo cáo JSON về CLI, tài khoản gcloud, ADC và dấu vết `aevo-512307` | 10 giây |
| **1.1** | Pha 1 | **`[MANUAL]`** | CTO / Quản trị GCP | [GCP Console — Tạo Project](https://console.cloud.google.com/projectcreate) & [Billing](https://console.cloud.google.com/billing) | Có `GCP_PROJECT_ID` công ty (`billingEnabled: true`) & chốt cứng `BQ_LOCATION` | 3 phút |
| **1.2** | Pha 1 | **`[MANUAL]`** | CTO / Quản trị GCP | [GCP Billing Budgets](https://console.cloud.google.com/billing/budgets) | Cảnh báo ngân sách tháng (`50%`, `80%`, `100%`) + tùy chọn Quota `QueryUsagePerDay` | 2 phút |
| **1.3** | Pha 1 | **`[MANUAL]`** | Kỹ sư / CTO | `company_onboarding_wizard.sh` *(hoặc `gcloud auth login --update-adc`)* | Hoàn tất đăng nhập OAuth trình duyệt trên profile cô lập `company-analytics` | 1 phút |
| **1.4** | Pha 1 | **`[APPROVAL GATE]`** | Agent sinh → Admin chạy | `company_gcp_migrate.py generate-iam-plan --output /tmp/provision_company_gcp_iam.sh` | Bật đủ API + tạo 3 Service Account + gắn IAM cấp Dataset | 2 phút |
| **2.1** | Pha 2 | **`[MANUAL]`** | Quản trị GA4 / MKT | [Google Analytics Admin](https://analytics.google.com/) → Data Streams & Data Retention | Lấy được `GA4_PROPERTY_ID`, `G-XXXXXXXXXX`, retention = 14 tháng, tùy chọn `GA4_MP_API_SECRET` | 2 phút |
| **2.2** | Pha 2 | **`[MANUAL]`** | Admin GA4 + Owner GCP | GA4 Admin → Product Links → **BigQuery Links** | Liên kết xong vào `<COMPANY_GCP_PROJECT_ID>` **đúng cùng `<BQ_LOCATION>`** (Daily + Streaming) | 2 phút |
| **2.3** | Pha 2 | **`[MANUAL]`** | Team Web / Mobile FE | Gắn `gtag.js` / GTM mã `G-XXXXXXXXXX` + gửi kèm `client_id` / `session_id` | Sự kiện hiện trên **GA4 DebugView** và đổ về `analytics_<id>` | 15–30 phút *(chạy song song)* |
| **3.1** | Pha 3 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py bootstrap-warehouse --mode <production\|demo> --apply` | Tạo đủ dataset + dựng xong bảng Silver (`stg_ga4_behavior_events`) & 3 bảng Gold Mart | 1–3 phút |
| **3.2** | Pha 3 | **`[AUTO]`** → **`[APPROVAL GATE]`** | Agent sinh → DevOps đặt lịch | `company_gcp_migrate.py render-sql --template incremental --output /tmp/scheduled_incremental_marts.sql` | Đặt lịch Scheduled Query / Dataform cuốn chiếu 3 ngày bằng `gns-bq-etl-runner` | 2 phút |
| **4.1** | Pha 4 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py configure-env ... --apply` | Tự ghi `.env` (`chmod 600`) cho `bigquery-bff`, `analytics-notebooks`, tùy chọn Frontend | 5 giây |
| **4.2** | Pha 4 | **`[AUTO]`** | AI Agent / DevOps | Khởi động lại BFF (`:4000`) + Partner Hub (`:5182`) *(hoặc deploy Cloud Run)* | Server chạy xanh và trỏ đúng `GCP_PROJECT_ID` công ty | 30 giây |
| **5.1** | Pha 5 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py verify ...` + chạy bộ test BFF / Notebooks / Dashboard | `overall: "PASS"` (`0` dấu vết cá nhân, Dry-Run `\$0` `< 25 MiB`, `/api/v1/health` khớp) | 1 phút |
| **6.1** | Pha 6 | **`[MANUAL]`** / **`[APPROVAL GATE]`** | Kỹ sư / Minh | `gcloud auth application-default revoke` + `gcloud auth revoke` + cập nhật MCP | Không còn phụ thuộc vào tài khoản cá nhân `aevo-512307` | 2 phút |

> **Tổng thời gian con người cần chạm tay**: **~10–12 phút** *(hoặc chạy 1 lần script Wizard `company_onboarding_wizard.sh` rồi giao toàn bộ phần còn lại cho AI Agent!)*.

---

## 4. Quy Trình Thực Thi Chi Tiết Từng Pha (Pha 0 → Pha 6)

### Chuẩn Bị 1 Lần Sau Khi Clone Repository
```bash
# Cài AI Agent Skill vào thư mục `.agents/skills/` của máy hiện tại
bash ga4-bigquery-company-connect/skill/install_skill.sh
```

Công cụ cần có trên máy: `gcloud` CLI, `bq` CLI (đi kèm Google Cloud SDK), `node` (`>= 20`), `npm`, `python3` (`>= 3.10`).
*(Lưu ý cho AI Agent: Tuyệt đối không tự ý cài `gcloud` CLI; nếu máy chưa cài, phải dừng lại xin phép người dùng và gửi [Hướng dẫn cài đặt Google Cloud CLI](https://cloud.google.com/sdk/docs/install)).*

---

### Pha 0 — Kiểm Toán Tiền Chuyển Đổi `[AUTO]`

Chạy kiểm toán chỉ đọc để kiểm kê công cụ, tài khoản đang đăng nhập và phát hiện mọi dấu vết cá nhân (`aevo-512307`):

```bash
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py audit --json
```

**Kết quả kỳ vọng**: JSON liệt kê đường dẫn các CLI, trạng thái `pointsToPersonalPoc`, siêu dữ liệu ADC *(tuyệt đối không in token/mật khẩu)* và danh sách các file `.env` còn chứa ID cá nhân.

---

### Pha 1 — Dự Án GCP Công Ty, Billing, Đăng Nhập & IAM Đặc Quyền Tối Thiểu `[MANUAL + APPROVAL GATE]`

#### Cách 1 (Khuyến nghị cho con người): Chạy Interactive Browser Wizard 6 Chặng `[MANUAL]`
Script Wizard tự động mở từng trang GCP Console / GA4 Admin trên trình duyệt, hướng dẫn từng cú click, ẩn input cho các khóa bí mật (`chmod 600`), hỗ trợ đăng nhập `gcloud` cô lập và in sẵn 3 lệnh tự động hóa cho bước tiếp theo:

```bash
bash .agents/skills/ga4-bigquery-company-connect/scripts/company_onboarding_wizard.sh
```

#### Cách 2 (Tự thao tác Console + Terminal):
1. **`[MANUAL]`** Đăng nhập [Google Cloud Console](https://console.cloud.google.com/) bằng **tài khoản Google Workspace của công ty**.
2. **`[MANUAL]`** Tạo hoặc chọn dự án đích (`<COMPANY_GCP_PROJECT_ID>`, ví dụ `gns-analytics-stag` hoặc `gns-analytics-prod`) bên trong Organization / Folder của công ty.
3. **`[MANUAL]`** Gắn **Cloud Billing Account** đang hoạt động tại [GCP Billing](https://console.cloud.google.com/billing).
   - *Vì sao bắt buộc?* Bản BigQuery Sandbox miễn phí sẽ **tự xóa bảng sau 60 ngày** và khóa tính năng GA4 Streaming Export (`events_intraday_*`). Khi gắn Billing, dự án vẫn được hưởng **miễn phí 1 TiB truy vấn/tháng + 10 GiB lưu trữ/tháng**!
4. **`[MANUAL]`** Chốt cứng **Vùng BigQuery (`BQ_LOCATION`)**:
   - **Khuyến nghị cho goodNstay (Việt Nam / Hàn Quốc / APAC)**: `asia-southeast1` (Singapore) hoặc `asia-northeast3` (Seoul).
   - **QUAN TRỌNG**: Không thể đổi vùng của dataset BigQuery sau khi đã tạo. GA4 Export, OLTP Replica và Gold Marts **BẮT BUỘC dùng chung 1 `BQ_LOCATION` duy nhất**.
5. **`[MANUAL]`** Tạo **Cảnh báo Ngân sách Billing (`50%`, `80%`, `100%`)** tại [GCP Billing Budgets](https://console.cloud.google.com/billing/budgets) và tùy chọn giới hạn trần `QueryUsagePerDay` trong **IAM & Admin → Quotas & System Limits**.
6. **`[MANUAL]`** Đăng nhập máy làm việc trên một **named configuration cô lập** (không làm xung đột tài khoản cá nhân):
   ```bash
   gcloud config configurations create company-analytics
   gcloud auth login --update-adc
   gcloud config set core/project <COMPANY_GCP_PROJECT_ID> --quiet
   gcloud auth application-default set-quota-project <COMPANY_GCP_PROJECT_ID> --quiet
   ```
7. **`[APPROVAL GATE]`** Sinh script bật API & phân quyền IAM đặc quyền tối thiểu (**0 file JSON key tĩnh**):
   ```bash
   python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py generate-iam-plan \
     --project-id <COMPANY_GCP_PROJECT_ID> \
     --location asia-southeast1 \
     --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
     --dataset-oltp gns_oltp_replica \
     --dataset-mart gns_analytics_mart \
     --developer-email dev@congty.com \
     --output /tmp/provision_company_gcp_iam.sh
   ```
   **CTO / Quản trị GCP kiểm tra kỹ file `/tmp/provision_company_gcp_iam.sh`** rồi mới chạy:
   ```bash
   bash /tmp/provision_company_gcp_iam.sh
   ```

---

### Pha 2 — Tài Sản GA4 Công Ty & Liên Kết BigQuery Export `[MANUAL]`

Do việc liên kết GA4 cần quyền quản trị trực tiếp trên giao diện Google Analytics Admin, pha này được đánh dấu **thủ công rõ ràng**:

1. **`[MANUAL]`** Mở [Google Analytics](https://analytics.google.com/) bằng tài khoản công ty (có quyền **Editor/Administrator** trên GA4 Property và **Owner** trên `<COMPANY_GCP_PROJECT_ID>`).
2. **`[MANUAL]`** Tạo/chọn riêng GA4 Property cho **Staging** và **Production** *(tuyệt đối không trộn lưu lượng QA Staging vào số liệu Production!)*.
3. **`[MANUAL]`** Lưu lại 2 mã định danh công khai:
   - **GA4 Property ID** (`Admin → Property Settings` → chuỗi số, vd: `412345678`)
   - **Measurement ID** (`Admin → Data collection and modification → Data streams → Web` → `G-XXXXXXXXXX`)
4. **`[MANUAL]`** Nâng **Event Data Retention** từ mặc định 2 tháng lên **14 tháng** (`Admin → Data collection and modification → Data retention`).
5. **`[MANUAL — Tùy chọn cho sự kiện Backend Server]`** Nếu bắn các sự kiện hậu đài qua Measurement Protocol (`auto_bid`, `offer_ttl_expired`, webhook `payment_complete`):
   - Vào `Admin → Data streams → Web → Measurement Protocol API secrets → Create`.
   - Lưu khóa bí mật vào **Google Cloud Secret Manager** *(không commit Git, không đặt vào biến `VITE_*` phía trình duyệt!)*.
   - Luôn kiểm thử payload bằng `POST https://www.google-analytics.com/debug/mp/collect` kèm `"validation_behavior": "ENFORCE_RECOMMENDATIONS"` *(endpoint `/mp/collect` thật luôn trả `HTTP 204` kể cả khi sai tên tham số!)*.
6. **`[MANUAL — BẮT BUỘC]`** Tạo liên kết GA4 → BigQuery Export:
   - Vào `Admin → Product Links → BigQuery Links → Link`.
   - Bấm **Choose a BigQuery project** → chọn `<COMPANY_GCP_PROJECT_ID>`.
   - Chọn **BigQuery Data Location** = **chính xác `<BQ_LOCATION>`** đã chốt ở Pha 1.
   - Bật **Daily** export (`events_YYYYMMDD` — **miễn phí \$0** tới 1.000.000 sự kiện/ngày trên GA4 Standard; tự bù sự kiện trễ trong 72h).
   - *(Khuyến nghị cho KPI "Hôm nay" gần thời gian thực)* Bật **Streaming** export (`events_intraday_YYYYMMDD` — không giới hạn số sự kiện/ngày, chỉ ~\$0.05/GB ≈ \$0.08 cho 1 triệu sự kiện; yêu cầu đã gắn Billing Account).
   - Bấm **Submit**. Google sẽ tự tạo dataset `analytics_<GA4_PROPERTY_ID>` (tối đa 24h với Daily; ~15 phút với Streaming sau sự kiện đầu tiên).
7. **`[MANUAL — Team Frontend]`** Gắn `gtag.js` hoặc GTM với mã `G-XXXXXXXXXX` của công ty, bắn đúng bộ 45 sự kiện chuẩn (`docs/analytics-and-schema/goodNstay_Dashboard_Event_Metadata_Mapping.md`), tuân thủ giới hạn GA4 (`<= 25` params/event, tên `<= 40` ký tự, giá trị chuỗi `<= 100` ký tự) và chuyển tiếp `client_id` + `session_id` lên Backend.

---

### Pha 3 — Dựng Kho BigQuery & SQL Marts Theo Kiến Trúc Medallion `[AUTO]`

Chọn **Chế độ A (Dữ liệu thật Công ty)** hoặc **Chế độ B (Dựng Sandbox Demo trong 5 phút trên GCP công ty)**:

#### Chế độ A — Production / Staging Dùng Dữ Liệu GA4 + OLTP Thật Của Công Ty `[AUTO]`
Điều kiện: `analytics_<GA4_PROPERTY_ID>` đã có ít nhất 1 bảng `events_*` và `<BQ_DATASET_OLTP>` đã đồng bộ đủ 4 bảng OLTP/RBAC (`partner_user_branch_access`, `partner_branches`, `bid_offers_and_orders`, `payout_batches` — xem schema tại `dashboard/bigquery-bff/schemas/oltp_*.json`).

```bash
# 1. Xem trước kế hoạch (Dry-Run, 0 thay đổi)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode production \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
  --dataset-oltp gns_oltp_replica \
  --dataset-mart gns_analytics_mart

# 2. Thực thi dựng tầng Silver + Gold lần đầu
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode production \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
  --dataset-oltp gns_oltp_replica \
  --dataset-mart gns_analytics_mart \
  --apply

# 3. Xuất SQL Scheduled Query cuốn chiếu 3 ngày cho vận hành tự động
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py render-sql \
  --template incremental \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
  --dataset-oltp gns_oltp_replica \
  --dataset-mart gns_analytics_mart \
  --output /tmp/scheduled_incremental_marts.sql
```

Sau đó đặt lịch chạy `/tmp/scheduled_incremental_marts.sql` trong **BigQuery Studio → Scheduled queries** (hoặc Dataform) mỗi **15–60 phút** dưới tài khoản `gns-bq-etl-runner@<COMPANY_GCP_PROJECT_ID>.iam.gserviceaccount.com`. Câu lệnh tự gộp `events_*` chính thức với `events_intraday_*` hôm nay (khử trùng ngày đã chốt) và chỉ cập nhật đúng cửa sổ 3 ngày gần nhất để tối ưu chi phí!

#### Chế độ B — Dựng Nhanh Sandbox Công Ty Trong 5 Phút (Chạy Thử Dashboard Ngay!) `[AUTO]`
Nếu CTO muốn xem ngay toàn bộ Optibide Partner Hub chạy sống trên **tài khoản GCP của công ty** trước khi hệ thống GA4/OLTP CDC thật đổ dữ liệu về:

```bash
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode demo \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 gns_sim_ga4 \
  --dataset-oltp gns_sim_oltp \
  --dataset-mart gns_analytics_mart \
  --apply
```

Lệnh này tự tạo đủ 3 dataset tại `<BQ_LOCATION>`, sinh và nạp 30 ngày dữ liệu mẫu GA4 + OLTP/RBAC (`0% PII`), rồi dựng đủ 4 bảng Silver & Gold có phân vùng/gom cụm tự động!

---

### Pha 4 — Cắm Cấu Hình Ứng Dụng Không Cần Sửa Code `[AUTO]`

Tự động tạo/cập nhật các file `.env` cục bộ (`chmod 600`, đã chặn trong `.gitignore`, tự sinh khóa ngẫu nhiên 64 ký tự hex cho `BFF_JWT_SECRET`):

```bash
# 1. Chạy thử xem trước (mọi khóa bí mật luôn được che <REDACTED_SECRET>)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py configure-env \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 <analytics_GA4_PROPERTY_ID_hoac_gns_sim_ga4> \
  --dataset-oltp <gns_oltp_replica_hoac_gns_sim_oltp> \
  --dataset-mart gns_analytics_mart \
  --reference-end-date <auto_hoac_2026-11-06> \
  --ga4-property-id <GA4_PROPERTY_ID> \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --cors-origins "http://localhost:5182,http://127.0.0.1:5182"

# 2. Ghi file cấu hình ra đĩa (chmod 600)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py configure-env \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 <analytics_GA4_PROPERTY_ID_hoac_gns_sim_ga4> \
  --dataset-oltp <gns_oltp_replica_hoac_gns_sim_oltp> \
  --dataset-mart gns_analytics_mart \
  --reference-end-date <auto_hoac_2026-11-06> \
  --ga4-property-id <GA4_PROPERTY_ID> \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --cors-origins "http://localhost:5182,http://127.0.0.1:5182" \
  --apply
```

> **Lưu ý quan trọng**: Dùng `--reference-end-date auto` cho dữ liệu thật đang chạy hàng ngày (tự trượt theo ngày UTC hôm nay / 7d / 30d). Chỉ dùng `--reference-end-date 2026-11-06` khi chạy Chế độ B (bộ dữ liệu Sandbox 30 ngày cố định).

Khởi chạy dịch vụ cục bộ *(hoặc triển khai `dashboard/bigquery-bff` lên Cloud Run gắn sẵn Service Account `gns-bq-bff-reader`)*:
```bash
# Terminal 1 — BigQuery BFF (:4000, tự động đọc dashboard/bigquery-bff/.env)
cd dashboard/bigquery-bff && npm run dev

# Terminal 2 — Optibide Partner Hub (:5182)
cd dashboard/dashboard && npm run dev
```

---

### Pha 5 — Cổng Kiểm Định Tự Động Toàn Diện `[AUTO]`

Chạy trình kiểm định tự động (xác nhận `0` dấu vết cá nhân, quyền `chmod 600`, khớp vùng `BQ_LOCATION`, cờ `requirePartitionFilter`, ước lượng Dry-Run `\$0` `< 25 MiB`, endpoint `/api/v1/health` sống và tùy chọn kiểm tra GA4 MP `/debug/mp/collect`):

```bash
# Tùy chọn: export GA4_MP_API_SECRET qua biến môi trường (không truyền secret lên dòng lệnh)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py verify \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart gns_analytics_mart \
  --bff-url http://127.0.0.1:4000 \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --json
```

Chạy thêm các bộ test tự động xác nhận không lỗi hồi quy:
```bash
# 1. Unit test & Viewport test của BigQuery BFF
cd dashboard/bigquery-bff && npm run typecheck && npm run test:unit && node --test dist/tests/viewport-embed.test.js

# 2. Unit test của Analytics Notebooks
analytics-notebooks/.venv/bin/python -W error -m unittest discover -s analytics-notebooks/tests -v

# 3. Unit test của bộ Migration Skill
python3 -W error -m unittest discover -s .agents/skills/ga4-bigquery-company-connect/tests -v

# 4. Đọc trực tiếp JSON trạng thái sống từ /api/v1/health
curl -sS http://127.0.0.1:4000/api/v1/health | python3 -m json.tool
```

**Bằng chứng đạt chuẩn trên `/api/v1/health`**: `"ok": true`, `"gcpProjectId": "<COMPANY_GCP_PROJECT_ID>"`, `"bqLocation": "<BQ_LOCATION>"`, `"datasets": { "ga4": "...", "oltp": "...", "mart": "..." }`, `"enableDryRunPreflight": true`, `"cumulativeEstimatedUsd": 0`.

---

## 5. Bảo Mật IAM Đặc Quyền Tối Thiểu, Xác Thực Không Key Tĩnh & Khiên Chi Phí

### 5.1 Ba Tài Khoản Dịch Vụ Tách Quyền (Tuyệt Đối Không Dùng `Owner`/`Editor` Hay JSON Key Tĩnh)

| Service Account | Thành phần sử dụng | Quyền cấp Project | Quyền cấp Dataset (Giới hạn chặt) | Quyền BỊ CẤM tuyệt đối |
| :--- | :--- | :--- | :--- | :--- |
| **`gns-bq-bff-reader`** | `dashboard/bigquery-bff` | `roles/bigquery.jobUser` | `dataViewer` trên `<BQ_DATASET_MART>` & `<BQ_DATASET_OLTP>` | **KHÔNG được đọc** bảng thô `analytics_<id>`; **KHÔNG có quyền ghi/xóa** ở bất kỳ đâu |
| **`gns-bq-etl-runner`** | Scheduled Queries / Dataform | `roles/bigquery.jobUser` | `dataViewer` trên GA4 + OLTP; `dataEditor` **CHỈ** trên `<BQ_DATASET_MART>` | **KHÔNG được ghi** vào dataset nguồn GA4 hoặc OLTP |
| **`gns-notebook-analyst`** | `analytics-notebooks` | `roles/bigquery.jobUser`, `roles/bigquery.readSessionUser` | `dataEditor` **CHỈ** trên `<BQ_DATASET_MART>` (để ghi bảng AI Insights) | **KHÔNG được ghi** vào dataset nguồn GA4 hoặc OLTP |

### 5.2 Ma Trận Cơ Chế Xác Thực Không Dùng Key Tĩnh Theo Môi Trường

- **Máy cá nhân Kỹ sư / AI Agent**: `gcloud auth login --update-adc` kết hợp tùy chọn **Service Account Impersonation** (`gcloud config set auth/impersonate_service_account gns-bq-bff-reader@<PROJECT>.iam.gserviceaccount.com` với quyền `roles/iam.serviceAccountTokenCreator`). Không bao giờ tải file `.json` private key về laptop.
- **GCP Production (Cloud Run / GKE / GCE)**: **Gắn trực tiếp (Attach)** `gns-bq-bff-reader@<PROJECT>.iam.gserviceaccount.com` vào Cloud Run service (hoặc GKE Workload Identity). SDK `@google-cloud/bigquery` tự lấy token ngắn hạn qua metadata server.
- **AWS / Azure / GitHub Actions / On-Prem**: Dùng **Workload Identity Federation (WIF)** — file config WIF không chứa private key.

### 5.3 Khóa Chi Phí Đa Tầng (Chi Phí Dự Kiến: `~$1–$5 / tháng` Với 10 Triệu Sự Kiện / 200 Khách Sạn)
1. **Khiên 6 Lớp Tại BFF (`costGuard.ts`)**: (1) Kiểm tra tĩnh SQL (chặn `SELECT *`, DML/DDL, nhiều câu lệnh), (2) Rate Limit theo user (`60 req/phút`, ép làm mới `10/phút`), (3) RAM Cache 2 tầng (`60s` hôm nay / `15p` lịch sử) + Singleflight chống nghẽn + BigQuery 24h Cache (`\$0`), (4) Cầu dao 24 giờ (`500 MiB/24h` ≈ `\$0.003/ngày`), (5) Kiểm tra nháp Dry-Run `\$0` trước mọi job, (6) Trần cứng `maximumBytesBilled` (`25 MiB` mặc định, kẹp tối đa `100 MiB`) + Timeout `10s`.
2. **Tối ưu Kho BigQuery**: `PARTITION BY metric_date` + `require_partition_filter = true` + `CLUSTER BY partner_id, branch_id` (~43 KB/truy vấn).
3. **Tầng GCP Console**: Cảnh báo Ngân sách Billing (`50%`, `80%`, `100%`) + BigQuery Project Custom Quota (`QueryUsagePerDay`).

---

## 6. Danh Sách Kiểm Tra Cứng Hóa Lên Production (Staging → Production)

Trước khi mở chính thức cho đối tác khách sạn trên `https://partner.goodnstay.com`:

- [ ] **Thay đăng nhập Demo (`/api/v1/auth/session`)**: Xác thực JWT thật của API Gateway công ty bằng **JWKS (RS256/ES256)** và tắt route login demo khi `NODE_ENV=production`.
- [ ] **Chuyển Cache & Rate Limiter sang Redis**: Đưa bộ nhớ cache/rate-limit/cầu dao 24h của `BigQueryCostGuard` sang **Redis / Memorystore** khi chạy nhiều replica Cloud Run/K8s.
- [ ] **Tắt Seed Fallback trên Production**: Đặt `BFF_OFFLINE_SEED_FALLBACK=false` để mọi lỗi mất kết nối GCP/IAM bắn cảnh báo ngay thay vì âm thầm hiển thị dữ liệu mẫu.
- [ ] **Khóa chặt CORS & CSP**: Đặt `CORS_ALLOWED_ORIGINS=https://partner.goodnstay.com` và `VIEWPORT_ALLOWED_ORIGINS=https://bi.goodnstay.com`; bỏ mọi wildcard tunnel.
- [ ] **Lưu Secret trên Secret Manager**: Đưa `BFF_JWT_SECRET`, `GA4_MP_API_SECRET` và `OPENAI_API_KEY` vào Google Cloud Secret Manager.
- [ ] **Đồng bộ OLTP thật**: Đẩy 4 bảng OLTP (`partner_user_branch_access`, `partner_branches`, `bid_offers_and_orders`, `payout_batches`) từ PostgreSQL sang `<BQ_DATASET_OLTP>` bằng **Datastream CDC** hoặc **BigQuery Storage Write API** (miễn phí 2 TiB/tháng).
- [ ] **Cắm công cụ BI thật (Tùy chọn)**: Chỉ cần cấu hình `VIEWPORT_PROVIDER=superset|metabase|looker` + `VIEWPORT_OVERVIEW_EMBED_URL` / `VIEWPORT_DEEP_EMBED_URL` trong `.env` của BFF — không sửa 1 dòng code Frontend!

---

## 7. Bảng Xử Lý Sự Cố Thường Gặp (Troubleshooting Matrix)

| Triệu chứng / Mã lỗi | Nguyên nhân gốc rễ | Cách khắc phục chính xác |
| :--- | :--- | :--- |
| `Not found: Dataset ... in location asia-southeast1` | GA4 BigQuery Link tạo ở `US` trong khi BFF/Mart đang đặt `asia-southeast1` (hoặc ngược lại) | Kiểm tra vùng bằng `bq show --format=json <PROJECT>:<DATASET>`. Tạo lại dataset/link bị lệch để GA4, OLTP, Mart và `BQ_LOCATION` khớp **100%**. |
| Chưa thấy dataset `analytics_<GA4_PROPERTY_ID>` ngay sau khi Link | GA4 Daily Export cần tối đa **24 giờ** để tạo bảng ngày đầu tiên | Bật thêm **Streaming Export** (`events_intraday_*`, xuất hiện sau ~15 phút từ sự kiện đầu tiên), HOẶC chạy tạm Chế độ B (`--mode demo`) trong lúc chờ đợt đầu. |
| `403 Access Denied: User does not have bigquery.jobs.create` | Tài khoản thiếu quyền cấp project `roles/bigquery.jobUser` *(chỉ có `dataViewer` là không đủ!)* | Cấp `roles/bigquery.jobUser` trên `<COMPANY_GCP_PROJECT_ID>` *(đã có sẵn trong script `generate-iam-plan`)*. |
| `PERMISSION_DENIED: quota project` trên máy cá nhân | ADC quota project vẫn trỏ vào `aevo-512307` cũ hoặc thiếu quyền `serviceusage.services.use` | Chạy `gcloud auth application-default set-quota-project <COMPANY_GCP_PROJECT_ID> --quiet` hoặc chạy lại `gcloud auth login --update-adc`. |
| `Cannot query over table without a filter over column(s) 'metric_date'` | Hàng rào an toàn `require_partition_filter = true` đang bảo vệ chi phí | Luôn thêm điều kiện `WHERE metric_date BETWEEN @startDate AND @endDate` khi chạy SQL thủ công. |
| Dashboard nối dữ liệu thật nhưng hiển thị `0` dòng | `BQ_REFERENCE_END_DATE` đang để ngày demo `2026-11-06` thay vì `auto` | Đặt `BQ_REFERENCE_END_DATE=auto` trong `dashboard/bigquery-bff/.env` và khởi động lại BFF. |
| `HTTP 400 BQ_COST_LIMIT_EXCEEDED` | Câu SQL ước tính quét vượt trần `BQ_MAX_BYTES_BILLED` (`25 MiB`) — **phí \$0!** | Kiểm tra lại câu SQL phải đọc bảng Gold Mart (`mart_*`) kèm lọc phân vùng `metric_date`, không quét bảng thô `events_*`. |
| GA4 Measurement Protocol trả `204` nhưng không lên báo cáo | Endpoint `/mp/collect` thật tự động nuốt lỗi định dạng | Bắn thử sang `POST https://www.google-analytics.com/debug/mp/collect` và sửa sạch mảng `validationMessages[]` *(đủ `client_id`, `session_id`, `engagement_time_msec`)*. |

---

## 8. Gỡ Bỏ Kết Nối Tài Khoản Cá Nhân (`aevo-512307` / Minh) & Phương Án Rollback

### Gỡ Bỏ An Toàn (Chỉ Thực Hiện Sau Khi Pha 5 Đạt 100% PASS)
1. Xác nhận `company_gcp_migrate.py audit --json` trả `"personalLeakCount": 0` và `"pointsToPersonalPoc": false`.
2. Trên các máy dùng chung, thu hồi phiên đăng nhập cá nhân:
   ```bash
   gcloud auth application-default revoke
   gcloud auth revoke <email-ca-nhan>
   gcloud config configurations activate company-analytics
   ```
3. Kiểm tra cấu hình MCP trên IDE (`~/.gemini/config/mcp_config.json`, v.v.) và đổi mọi tham số project BigQuery/GCP từ `aevo-512307` sang `<COMPANY_GCP_PROJECT_ID>`.
4. Theo dõi GCP Cloud Monitoring trên `aevo-512307` trong **48 giờ** để chắc chắn lượng BigQuery job về `0` trước khi lưu trữ hoặc xóa dataset POC cá nhân.

### Phương Án Rollback Tức Thì (< 30 Giây, Không Gián Đoạn)
Vì không sửa mã nguồn cứng theo bất kỳ tài khoản nào, nếu cần quay lui:
- Đổi lại `GCP_PROJECT_ID`, `BQ_LOCATION`, `BQ_DATASET_*` trong `dashboard/bigquery-bff/.env` (hoặc chuyển Cloud Run traffic về revision trước đó) và khởi động lại BFF.
- Đối tác vẫn luôn xem được dữ liệu tức thì qua chế độ `Local JSON` hoặc revision trước.

---

## 9. Prompt Bàn Giao Copy-Paste Cho CTO Giao Việc Trực Tiếp Cho AI Agent (Tiếng Việt)

> Sau khi hoàn tất ~10 phút thao tác trình duyệt *(hoặc chạy xong `company_onboarding_wizard.sh`)*, CTO chỉ cần copy đoạn prompt sau dán vào Antigravity / Claude Code / Codex để Agent tự làm trọn gói:

```text
Hãy kích hoạt skill `ga4-bigquery-company-connect` (nếu thư mục `.agents/skills/ga4-bigquery-company-connect/` chưa có trên máy này, hãy cài trước bằng lệnh `bash ga4-bigquery-company-connect/skill/install_skill.sh`).

Thực hiện chuyển đổi toàn bộ stack GA4 & BigQuery của goodNstay (`dashboard/bigquery-bff`, `analytics-notebooks`, `dashboard/dashboard`) từ POC cá nhân (`aevo-512307`) sang tài khoản GCP & GA4 của công ty với bộ thông số sau:
- GCP_PROJECT_ID công ty: <MA_DU_AN_GCP_CONG_TY>
- BQ_LOCATION đã khóa: <asia-southeast1 | asia-northeast3 | US>
- Chế độ dựng kho (Mode): <production | demo>
- GA4_PROPERTY_ID: <MA_SO_GA4_PROPERTY>
- GA4_MEASUREMENT_ID: <G-XXXXXXXXXX>
- BQ_DATASET_GA4: <analytics_GA4_PROPERTY_ID hoặc gns_sim_ga4>
- BQ_DATASET_OLTP: <gns_oltp_replica hoặc gns_sim_oltp>
- BQ_DATASET_MART: gns_analytics_mart
- BQ_REFERENCE_END_DATE: <auto | 2026-11-06>
- CORS_ALLOWED_ORIGINS: <https://partner.stag.goodnstay.com,http://localhost:5182>
- Email dev để bật SA Impersonation không dùng JSON key (tùy chọn): <dev@congty.com>

Quy tắc thực thi bắt buộc:
1. Chạy Pha 0 `audit --json` trước tiên.
2. Tôn trọng tuyệt đối ranh giới [MANUAL] và [APPROVAL GATE]: sinh file script IAM & API (`/tmp/provision_company_gcp_iam.sh`) và dừng lại chờ tôi duyệt trước khi thay đổi bất kỳ IAM/API/Billing nào trên GCP.
3. Chạy đầy đủ các bước [AUTO] (`bootstrap-warehouse`, `render-sql --template incremental`, `configure-env --apply`, và `verify --json`) theo nguyên tắc luôn `--dry-run` xem trước rồi mới `--apply`.
4. Tuyệt đối không in lộ mật khẩu/token/secret và không tạo file JSON key tĩnh.
5. Cuối cùng trả về bảng kiểm định PASS/FAIL chi tiết và liệt kê rõ (nếu có) những việc thủ công còn lại.
```
