
import os
import json
import requests
from datetime import datetime, timezone, timedelta

from crawler import get_new_documents


VN_TZ = timezone(timedelta(hours=7))
STATE_FILE = "state.json"


def vietnam_now():
    return datetime.now(VN_TZ)


def load_state():
    if not os.path.exists(STATE_FILE):
        return {"sent_documents": []}

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            state = json.load(file)

        if not isinstance(state, dict):
            return {"sent_documents": []}

        state.setdefault("sent_documents", [])
        return state

    except (json.JSONDecodeError, OSError):
        print("Không đọc được state.json. Khởi tạo trạng thái mới.")
        return {"sent_documents": []}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)


def send_telegram(message):
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not bot_token or not chat_id:
        raise RuntimeError(
            "Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID trong GitHub Secrets."
        )

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    response = requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": message,
            "disable_web_page_preview": True,
        },
        timeout=30,
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(f"Telegram trả về lỗi: {result}")


def build_report(documents):
    today = vietnam_now().strftime("%d/%m/%Y")

    if not documents:
        return (
            "📌 BẢN TIN PHÁP LUẬT HẰNG NGÀY\n\n"
            f"Ngày kiểm tra: {today}\n\n"
            "Không phát hiện văn bản mới trong phạm vi theo dõi."
        )

    lines = [
        "📌 VĂN BẢN PHÁP LUẬT MỚI",
        f"Ngày kiểm tra: {today}",
        f"Tổng số văn bản: {len(documents)}",
        "",
    ]

    for index, document in enumerate(documents, start=1):
        lines.extend([
            f"{index}. {document.get('title', 'Chưa có tiêu đề')}",
            f"Số hiệu: {document.get('number', 'Chưa xác định')}",
            f"Ngày ban hành: {document.get('issue_date', 'Chưa xác định')}",
            f"Loại văn bản: {document.get('type', 'Chưa xác định')}",
            f"Link: {document.get('url', '')}",
            "",
        ])

    return "\n".join(lines)


def main():
    state = load_state()
    sent_documents = set(state.get("sent_documents", []))

    # Kiểm tra nguồn dữ liệu và gửi cảnh báo nếu hệ thống gặp lỗi.
    try:
        documents = get_new_documents(
            days=3,
            max_items=30,
        )

    except Exception as exc:
        error_report = (
            "⚠️ CẢNH BÁO: KHÔNG THỂ KIỂM TRA VĂN BẢN PHÁP LUẬT\n\n"
            f"Thời gian: {vietnam_now().strftime('%d/%m/%Y %H:%M')}\n"
            f"Lỗi: {type(exc).__name__}: {exc}\n\n"
            "Hệ thống chưa thể xác minh dữ liệu hôm nay. "
            "Đây không phải thông báo không có văn bản mới."
        )

        print(error_report)
        send_telegram(error_report)

        # Giữ trạng thái workflow là thất bại để dễ phát hiện lỗi.
        raise

    # Chỉ lấy những văn bản chưa từng gửi.
    new_documents = []

    for document in documents:
        document_url = document.get("url", "").strip()

        if not document_url:
            continue

        if document_url not in sent_documents:
            new_documents.append(document)

    report = build_report(new_documents)

    # Gửi thông báo Telegram.
    send_telegram(report)

    # Chỉ cập nhật lịch sử sau khi gửi Telegram thành công.
    for document in new_documents:
        document_url = document.get("url", "").strip()

        if document_url:
            sent_documents.add(document_url)

    state["sent_documents"] = sorted(sent_documents)
    save_state(state)

    print(
        f"Hoàn tất lúc {vietnam_now().strftime('%d/%m/%Y %H:%M')}. "
        f"Số văn bản mới: {len(new_documents)}"
    )


if __name__ == "__main__":
    main()
