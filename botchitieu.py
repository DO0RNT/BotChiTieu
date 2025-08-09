import logging
import datetime
import re
import pytz
from io import BytesIO
from telegram import Update, constants
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)

balance = 0
transactions = {
    "canhan_batbuoc": [], "canhan_banthan": [],
    "tietkiem": [], "dautu": [], "phatsinh": []
}

money_inflow = []

weekly_plan = {
    "canhan_batbuoc": 0, "canhan_banthan": 0,
    "tietkiem": 0, "dautu": 0, "phatsinh": 0
}

last_reset_date = None

is_activated = False
activation_key = "goodluck123"

financial_goals = {}

overspending_config = {}

def escape(text):
    if not isinstance(text, str):
        return str(text)
    return re.sub(r'([_*\[\]()~`>#+=|{}.!\\-])', r'\\\1', text)

def parse_amount(s):
    s = s.lower().replace(",", "").replace(".", "")
    if "k" in s:
        return int(float(s.replace("k", "")) * 1000)
    elif "m" in s or "tr" in s:
        return int(float(s.replace("m", "").replace("tr", "")) * 1_000_000)
    try:
        return int(s)
    except:
        return 0

async def check_activation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    global is_activated
    if update.message and update.message.text and update.message.text.startswith("/start"):
        return True
    if not is_activated:
        await update.message.reply_text("⚠️ Bot chưa được kích hoạt. Vui lòng liên hệ admin để lấy key và sử dụng lệnh `/key <your_key>`.")
        return False
    return True

async def activate_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_activated, activation_key
    args = context.args
    if len(args) != 1:
        await update.message.reply_text("❗ Vui lòng nhập key kích hoạt. Ví dụ: `/key 117726pk`")
        return
    provided_key = args[0]
    if provided_key == activation_key:
        is_activated = True
        await update.message.reply_text("✅ Bot đã được kích hoạt thành công! Sử dụng lệnh `/help` để xem danh sách các lệnh.")
    else:
        await update.message.reply_text("❌ Key kích hoạt không đúng. Vui lòng kiểm tra lại.")

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    start_text = (
        "👋 \\*Chào mừng bạn đến với Bot quản lý chi tiêu\\!\\*\n\n"
        "🔑 Để sử dụng bot, vui lòng nhập key kích hoạt bằng lệnh `/key <your_key>` \\(liên hệ admin để lấy key\\)\\."
    )
    await update.message.reply_text(start_text, parse_mode=constants.ParseMode.MARKDOWN_V2)

async def handle_transaction(update: Update, context: ContextTypes.DEFAULT_TYPE, category: str):
    if not await check_activation(update, context):
        return
    global balance, financial_goals
    args = context.args
    if category == "canhan":
        if len(args) < 2:
            await update.message.reply_text(f"❗ Ví dụ: /{category} batbuoc|banthan <số tiền> <lý do>")
            return
        subcat = args[0].lower()
        amount = parse_amount(args[1]) if len(args) >= 2 else 0
        reason = " ".join(args[2:]) if len(args) > 2 else ""
        if subcat not in ["batbuoc", "banthan"]:
            await update.message.reply_text("❗ Dùng: /canhan batbuoc|banthan số tiền lý do")
            return
        full_cat = f"canhan_{subcat}"
        goal_name = None
    else:
        if len(args) < 2:
            await update.message.reply_text(f"❗ Ví dụ: /{category} <số tiền> <lý do> [tên mục tiêu (nếu có)]")
            return
        amount = parse_amount(args[0])
        if category in ["tietkiem", "dautu"] and len(args) >= 3:
            reason = " ".join(args[1:-1])
            goal_name = " ".join(args[2:][-1:]) if len(args) > 2 else None
            if goal_name == "":
                goal_name = None
        else:
            reason = " ".join(args[1:])
            goal_name = None
        full_cat = category
    if amount <= 0:
        await update.message.reply_text("❗ Số tiền không hợp lệ.")
        return
    now = datetime.datetime.now()
    transactions[full_cat].append({
        "amount": amount, "reason": reason, "time": now
    })
    balance -= amount
    icons = {
        "canhan_batbuoc": "📌", "canhan_banthan": "🛍️",
        "tietkiem": "💰", "dautu": "📈", "phatsinh": "⚠️"
    }
    message = f"{icons[full_cat]} Giao dịch đã ghi ({now.strftime('%d/%m/%Y %H:%M')}):\n"
    message += f"💸 `{amount:,}` VNĐ\n"
    message += f"✏️ {escape(reason)}\n"
    message += f"💼 Số dư: `{balance:,}` VNĐ"
    await update.message.reply_text(message, parse_mode=constants.ParseMode.MARKDOWN_V2)
    if goal_name and category in ["tietkiem", "dautu"]:
        found_goal = False
        for name, goal in financial_goals.items():
            if name.lower() == goal_name.lower():
                goal["saved"] = goal.get("saved", 0) + amount
                await update.message.reply_text(f"💰 Đã thêm `{amount:,}` VNĐ vào mục tiêu '{escape(name)}' ({escape(now.strftime('%d/%m/%Y %H:%M'))}).", parse_mode=constants.ParseMode.MARKDOWN_V2)
                await check_goal_progress(update, context, name, goal)
                found_goal = True
                break
        if not found_goal:
            await update.message.reply_text(f"⚠️ Không tìm thấy mục tiêu '{escape(goal_name)}'.", parse_mode=constants.ParseMode.MARKDOWN_V2)
    await check_and_warn_overspending(update, context)

async def check_goal_progress(update: Update, context: ContextTypes.DEFAULT_TYPE, goal_name: str, goal: dict):
    target = goal["amount"]
    saved = goal.get("saved", 0)
    progress = (saved / target) * 100 if target > 0 else 0
    if progress >= 100:
        await update.message.reply_text(f"🎉 *Chúc mừng!* Bạn đã đạt được mục tiêu '{escape(goal_name)}'!", parse_mode=constants.ParseMode.MARKDOWN_V2)
    elif progress >= 75 and not goal.get("notified_75", False):
        await update.message.reply_text(f"🚀 Bạn đã đạt được 75\\% mục tiêu '{escape(goal_name)}'!", parse_mode=constants.ParseMode.MARKDOWN_V2)
        goal["notified_75"] = True
    elif progress >= 50 and not goal.get("notified_50", False):
        await update.message.reply_text(f"💪 Bạn đã đi được nửa chặng đường đến mục tiêu '{escape(goal_name)}'!", parse_mode=constants.ParseMode.MARKDOWN_V2)
        goal["notified_50"] = True
    elif progress >= 25 and not goal.get("notified_25", False):
        await update.message.reply_text(f"👍 Bạn đã đạt được 25\\% mục tiêu '{escape(goal_name)}'!", parse_mode=constants.ParseMode.MARKDOWN_V2)
        goal["notified_25"] = True

async def themdongtien(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    global balance, money_inflow
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("❗ Ví dụ: /themdongtien 500k lương")
        return
    amount = parse_amount(args[0])
    reason = " ".join(args[1:])
    if amount <= 0:
        await update.message.reply_text("❗ Số tiền không hợp lệ.")
        return
    now = datetime.datetime.now()
    balance += amount
    money_inflow.append({"amount": amount, "reason": reason, "time": now})
    message = f"➕ Đã thêm tiền vào ví ({now.strftime('%d/%m/%Y %H:%M')}):\n💸 `{amount:,}` VNĐ\n✏️ {escape(reason)}\n💼 Số dư: `{balance:,}` VNĐ"
    await update.message.reply_text(message, parse_mode=constants.ParseMode.MARKDOWN_V2)

async def lichsu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    msg = [f"🧾 *Lịch sử giao dịch*\n💼 Số dư: `{balance:,}` VNĐ"]
    names = {
        "canhan_batbuoc": "📌 Chi tiêu bắt buộc",
        "canhan_banthan": "🛍️ Chi tiêu bản thân",
        "tietkiem": "💰 Tiết kiệm",
        "dautu": "📈 Đầu tư",
        "phatsinh": "⚠️ Chi phí phát sinh"
    }
    for cat in transactions:
        msg.append(f"\n*{names[cat]}*:")
        if not transactions[cat]:
            msg.append("  _(Không có giao dịch)_")
        else:
            for i, t in enumerate(transactions[cat], 1):
                msg.append(f"  {i}. 💸 `{t['amount']:,}` VNĐ\n  ✏️ {escape(t['reason'])} ({t['time'].strftime('%d/%m/%Y %H:%M')})")
    if money_inflow:
        msg.append("\n*💰 Lịch sử thêm tiền:*")
        for inflow in money_inflow:
            msg.append(f"  - 💸 `{inflow['amount']:,}` VNĐ ({inflow['time'].strftime('%d/%m/%Y %H:%M')}) - {escape(inflow['reason'])}")
    full_message = "\n".join(msg)
    await update.message.reply_text(full_message, parse_mode=constants.ParseMode.MARKDOWN_V2)

async def down(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    msg = [
        "<!DOCTYPE html>",
        "<html lang='vi'>",
        "<head>",
        "<meta charset='UTF-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1.0'>",
        "<title>Lịch Sử Chi Tiêu</title>",
        "<style>",
        "body { font-family: sans-serif; }",
        ".transaction-category { font-weight: bold; margin-top: 1em; }",
        ".transaction-item { margin-left: 1em; }",
        ".balance { font-weight: bold; margin-bottom: 1em; }",
        ".money-inflow-category { font-weight: bold; margin-top: 1em; }",
        ".money-inflow-item { margin-left: 1em; }",
        "</style>",
        "</head>",
        "<body>",
        f"<h1 style='text-align: center;'>LỊCH SỬ CHI TIÊU</h1>",
        f"<p class='balance'><b>Tổng số dư:</b> {balance:,} VNĐ</p>"
    ]
    names = {
        "canhan_batbuoc": "📌 Chi tiêu bắt buộc",
        "canhan_banthan": "🛍️ Chi tiêu bản thân",
        "tietkiem": "💰 Tiết kiệm",
        "dautu": "📈 Đầu tư",
        "phatsinh": "⚠️ Chi phí phát sinh"
    }
    for cat in transactions:
        msg.append(f"<div class='transaction-category'>{names[cat]}</div>")
        if not transactions[cat]:
            msg.append("<div class='transaction-item'><i>Không có giao dịch</i></div>")
        else:
            for i, t in enumerate(transactions[cat], 1):
                msg.append(f"<div class='transaction-item'>{i}. <b>{t['amount']:,} VNĐ</b> - {escape(t['reason'])} ({t['time'].strftime('%d/%m/%Y %H:%M')})</div>")
    if money_inflow:
        msg.append("<div class='money-inflow-category'>💰 Lịch sử thêm tiền:</div>")
        for inflow in money_inflow:
            msg.append(f"<div class='money-inflow-item'><b>{inflow['amount']:,} VNĐ</b> ({inflow['time'].strftime('%d/%m/%Y %H:%M')}) - {escape(inflow['reason'])}</div>")
    msg.append("</body>")
    msg.append("</html>")
    html_content = "\n".join(msg)
    buffer = BytesIO(html_content.encode('utf-8'))
    buffer.seek(0)
    await update.message.reply_document(document=buffer, filename="lichsu_chitieu.html")

async def dutoan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    args = context.args
    temp = weekly_plan.copy()
    for i in range(0, len(args) - 1, 2):
        key = args[i].lower()
        if key in temp:
            try:
                temp[key] = parse_amount(args[i + 1])
            except ValueError:
                await update.message.reply_text(f"❗ Số tiền cho '{key}' không hợp lệ. Vui lòng kiểm tra lại.")
                return
    weekly_plan.update(temp)
    emoji = {
        "canhan_batbuoc": "📌", "canhan_banthan": "🛍️",
        "tietkiem": "💰", "dautu": "📈", "phatsinh": "⚠️"
    }
    await update.message.reply_text(
        "📅 Đã cập nhật dự toán tuần:\n" +
        "\n".join([f"{emoji[k]} {k}: `{v:,}` VNĐ" for k, v in weekly_plan.items()]),
        parse_mode=constants.ParseMode.MARKDOWN_V2
    )

async def thongke(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    msg = [f"📊 *Thống kê tuần này*", f"💼 *Số dư:* `{balance:,}` VNĐ"]
    emoji = {
        "canhan_batbuoc": "📌", "canhan_banthan": "🛍️",
        "tietkiem": "💰", "dautu": "📈", "phatsinh": "⚠️"
    }
    names = {
        "canhan_batbuoc": "Chi tiêu bắt buộc",
        "canhan_banthan": "Chi tiêu bản thân",
        "tietkiem": "Tiết kiệm",
        "dautu": "Đầu tư",
        "phatsinh": "Chi phí phát sinh"
    }
    for cat in transactions:
        spent = sum(t["amount"] for t in transactions[cat])
        plan = weekly_plan[cat]
        status = "🔴 Vượt dự toán" if spent > plan else "🟡 Đúng dự toán" if spent == plan else "🟢 Còn dư"
        msg.append(
            f"\n{emoji[cat]} *{names[cat]}*\n\\- Đã chi: `{spent:,}` VNĐ\n\\- Dự toán: `{plan:,}` VNĐ\n\\- {escape(status)}"
        )
    await update.message.reply_text("\n".join(msg), parse_mode=constants.ParseMode.MARKDOWN_V2)

async def set_goal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    global financial_goals
    args = context.args
    if len(args) < 3:
        await update.message.reply_text("❗ Vui lòng nhập: `/muctieu <tên mục tiêu> <số tiền> <thời hạn (ví dụ: 1 tháng, 2 tuần)>`")
        return
    goal_name_parts = args[:-2]
    goal_name = " ".join(goal_name_parts)
    try:
        goal_amount_str = args[-2]
        goal_amount = parse_amount(goal_amount_str)
        if goal_amount <= 0:
            raise ValueError
    except (ValueError, IndexError):
        await update.message.reply_text("❗ Số tiền mục tiêu không hợp lệ. Vui lòng kiểm tra lại định dạng.")
        return
    deadline_str = args[-1]
    now = datetime.datetime.now()
    message = f"🎯 Mục tiêu '{goal_name}' với số tiền `{goal_amount:,}` VNĐ và thời hạn '{deadline_str}' đã được đặt ({now.strftime('%d/%m/%Y %H:%M')})."
    await update.message.reply_text(escape(message), parse_mode=constants.ParseMode.MARKDOWN_V2)
    financial_goals[goal_name] = {"amount": goal_amount, "deadline": deadline_str, "saved": 0, "created_at": now}

async def configure_overspending_alert(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    global overspending_config
    args = context.args
    if len(args) != 2:
        await update.message.reply_text("❗ Vui lòng nhập: `/cauhinh_canhbao <mức phần trăm> <tháng|tuần>`", parse_mode=constants.ParseMode.MARKDOWN_V2)
        return
    try:
        percentage = int(args[0])
        if not 1 <= percentage <= 100:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❗ Mức phần trăm không hợp lệ \\(1\\-100\\)\\.", parse_mode=constants.ParseMode.MARKDOWN_V2)
        return
    period = args[1].lower()
    if period not in ["thang", "tuan"]:
        await update.message.reply_text("❗ Kỳ hạn phải là 'tháng' hoặc 'tuần'\\.", parse_mode=constants.ParseMode.MARKDOWN_V2)
        return
    overspending_config["percentage"] = percentage
    overspending_config["period"] = period
    await update.message.reply_text(
        f"📢 Đã cấu hình cảnh báo vượt chi tiêu ở mức `{percentage}\\%` cho kỳ hạn `{period}`\\.",
        parse_mode=constants.ParseMode.MARKDOWN_V2
    )

async def check_and_warn_overspending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global overspending_config, weekly_plan, transactions
    if not overspending_config:
        return
    percentage = overspending_config.get("percentage")
    period = overspending_config.get("period")
    if period == "tuan":
        total_spent = sum(sum(t["amount"] for t in transactions[cat]) for cat in transactions)
        total_budget = sum(weekly_plan.values())
        if total_budget > 0 and (total_spent / total_budget) * 100 > percentage:
            await update.message.reply_text(f"⚠️ *Cảnh báo vượt chi tiêu!* Bạn đã chi tiêu hơn `{percentage}\\%` dự toán tuần ({total_spent:,} VNĐ / {total_budget:,} VNĐ).", parse_mode=constants.ParseMode.MARKDOWN_V2)
    elif period == "thang":
        now = datetime.datetime.now()
        first_day_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        monthly_transactions = {}
        for cat, trans_list in transactions.items():
            monthly_transactions[cat] = [t for t in trans_list if t["time"] >= first_day_of_month]
        total_spent_month = sum(sum(t["amount"] for t in monthly_transactions[cat]) for cat in monthly_transactions)
        total_budget_month = sum(weekly_plan.values()) * 4
        if total_budget_month > 0 and (total_spent_month / total_budget_month) * 100 > percentage:
            await update.message.reply_text(f"⚠️ *Cảnh báo vượt chi tiêu!* Bạn đã chi tiêu hơn `{percentage}\\%` dự toán tháng (ước tính) ({total_spent_month:,} VNĐ / {total_budget_month:,} VNĐ).", parse_mode=constants.ParseMode.MARKDOWN_V2)

async def xem_muctieu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    global financial_goals
    if not financial_goals:
        await update.message.reply_text("Bạn chưa đặt mục tiêu tài chính nào.", parse_mode=constants.ParseMode.MARKDOWN_V2)
        return
    msg = ["🎯 *Các mục tiêu tài chính của bạn:*\n"]
    now = datetime.datetime.now()
    for name, goal in financial_goals.items():
        target = goal['amount']
        saved = goal.get('saved', 0)
        progress = (saved / target) * 100 if target > 0 else 0
        remaining = target - saved
        deadline_str = goal['deadline']
        created_at = goal.get('created_at')
        goal_info = f"- *{escape(name)}*: `{target:,}` VNĐ ({escape('Đã đạt:')} `{saved:,}` VNĐ, {escape('Còn lại:')} `{remaining:,}` VNĐ, {progress:.2f}{escape('%')}) - {escape('Thời hạn:')} {escape(deadline_str)}"
        if created_at:
            goal_info += f" ({escape('Đặt lúc:')} {created_at.strftime('%d/%m/%Y %H:%M')})"
        msg.append(goal_info)
        try:
            deadline_date = datetime.datetime.strptime(deadline_str, '%d/%m/%Y')
            time_diff = deadline_date - now
            if 0 <= time_diff.days <= 7:
                msg.append(f"  ⚠️ *Sắp đến hạn!* Còn {time_diff.days} ngày.")
            elif time_diff.days < 0:
                msg.append(f"  ⏰ *Đã quá hạn!* Đã qua {abs(time_diff.days)} ngày.")
        except ValueError:
            pass
    await update.message.reply_text("\n".join(msg), parse_mode=constants.ParseMode.MARKDOWN_V2)

async def xoa_muctieu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    global financial_goals
    args = context.args
    if not args:
        await update.message.reply_text("❗ Vui lòng nhập tên mục tiêu bạn muốn xóa\\. Ví dụ: `/xoa_muctieu mua xe`", parse_mode=constants.ParseMode.MARKDOWN_V2)
        return
    goal_name_to_delete = " ".join(args).lower()
    deleted = False
    for name in list(financial_goals.keys()):
        if name.lower() == goal_name_to_delete:
            del financial_goals[name]
            await update.message.reply_text(
                f"🗑️ Đã xóa mục tiêu '{escape(name)}' lúc \\({escape(datetime.datetime.now().strftime('%d/%m/%Y %H:%M'))}\\)\\.",
                parse_mode=constants.ParseMode.MARKDOWN_V2
            )
            deleted = True
            break
    if not deleted:
        await update.message.reply_text(
            f"⚠️ Không tìm thấy mục tiêu '{escape(goal_name_to_delete)}'\\.",
            parse_mode=constants.ParseMode.MARKDOWN_V2
        )

async def capnhat_muctieu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    global financial_goals
    args = context.args
    if len(args) < 3:
        await update.message.reply_text("❗ Vui lòng nhập: `/capnhat_muctieu <tên mục tiêu> <amount/deadline> <giá trị mới>`", parse_mode=constants.ParseMode.MARKDOWN_V2)
        return
    goal_name_to_update = args[0]
    field_to_update = args[1].lower()
    new_value = " ".join(args[2:])
    now = datetime.datetime.now()
    if goal_name_to_update in financial_goals:
        if field_to_update == "amount":
            try:
                new_amount = parse_amount(new_value)
                if new_amount <= 0:
                    raise ValueError
                financial_goals[goal_name_to_update]["amount"] = new_amount
                await update.message.reply_text(
                    f"✍️ Đã cập nhật số tiền mục tiêu '{escape(goal_name_to_update)}' thành `{new_amount:,}` VNĐ lúc \\({escape(now.strftime('%d/%m/%Y %H:%M'))}\\)\\.",
                    parse_mode=constants.ParseMode.MARKDOWN_V2
                )
            except ValueError:
                await update.message.reply_text("❗ Số tiền không hợp lệ\\.", parse_mode=constants.ParseMode.MARKDOWN_V2)
        elif field_to_update == "deadline":
            financial_goals[goal_name_to_update]["deadline"] = new_value
            await update.message.reply_text(
                f"✍️ Đã cập nhật thời hạn cho mục tiêu '{escape(goal_name_to_update)}' thành '{escape(new_value)}' lúc \\({escape(now.strftime('%d/%m/%Y %H:%M'))}\\)\\.",
                parse_mode=constants.ParseMode.MARKDOWN_V2
            )
        else:
            await update.message.reply_text(
                "❗ Trường cập nhật không hợp lệ\\. Chỉ có thể cập nhật 'amount' hoặc 'deadline'\\.",
                parse_mode=constants.ParseMode.MARKDOWN_V2
            )
    else:
        await update.message.reply_text(
            f"⚠️ Không tìm thấy mục tiêu '{escape(goal_name_to_update)}'\\.",
            parse_mode=constants.ParseMode.MARKDOWN_V2
        )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_activation(update, context):
        return
    help_text = (
        "👋 *Bot quản lý chi tiêu*\n\n"
        "🎯 *Đặt mục tiêu tài chính:*\n"
        "`/muctieu <tên mục tiêu> <số tiền> <thời hạn (ví dụ: 1thang , 2tuan)>`\n\n"
        "`VD: /muctieu muaiphone 6m 1thang`\n\n"
        "👀 *Xem danh sách mục tiêu:* `/xem_muctieu`\n\n"
        "🗑️ *Xóa mục tiêu:* `/xoa_muctieu <tên mục tiêu>`\n\n"
        "✍️ *Cập nhật mục tiêu:* `/capnhat_muctieu <tên mục tiêu> <amount/deadline> <giá trị mới>`\n"
        f"`\\(Ví dụ: {escape('/capnhat_muctieu muaxe amount 550tr')} hoặc {escape('/capnhat_muctieu muaiphone deadline 31/12/2025')}\\)`\n\n"
        "📢 *Cảnh báo vượt chi tiêu:*\n"
        "`/cauhinh_canhbao <mức phần trăm> <tháng|tuần>`\n"
        f"`\\(Ví dụ: {escape('/cauhinh_canhbao 80 tuan')} - Cảnh báo khi chi tiêu vượt 80\\% dự toán mỗi tuần hoặc tháng \\)`\n\n"
        "📌 *Các lệnh sử dụng:*\n\n"
        "➕ *Thêm tiền vào ví:*\n"
        "`/themdongtien <số tiền> <lý do>`\n\n"
        "💰 *Tiết kiệm:* `/tietkiem <số tiền> <lý do> [tên mục tiêu]`\n"
        "📈 *Đầu tư:* `/dautu <số tiền> <lý do> [tên mục tiêu]`\n"
        "📌 *Chi tiêu cá nhân bắt buộc:*\n"
        "`/canhan batbuoc <số tiền> <lý do>`\n\n"
        "🛍️ *Chi tiêu cá nhân cho bản thân:*\n"
        "`/canhan banthan <số tiền> <lý do>`\n\n"
        "⚠️ *Chi phí phát sinh:*\n"
        "`/phatsinh <số tiền> <lý do>`\n\n"
        "📅 *Đặt dự toán cho tuần:*\n"
        "`/dutoan <danh mục1> <số tiền1> <danh mục2> <số tiền2> ...`\n"
        f"`\\(Ví dụ: {escape('/dutoan canhan_batbuoc 1tr canhan_banthan 500k')}\\)`\n\n"
        "📊 *Xem thống kê chi tiêu:* `/thongke`\n"
        "🧾 *Xem lịch sử giao dịch:* `/lichsu`\n"
        "📄 *Tải file HTML chi tiêu:* `/down`\n"
    )
    await update.message.reply_text(help_text, parse_mode=constants.ParseMode.MARKDOWN_V2)

def main():
    app = ApplicationBuilder().token("TOKEN").build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("key", activate_bot))
    app.add_handler(CommandHandler("themdongtien", themdongtien))
    app.add_handler(CommandHandler("canhan", lambda u, c: handle_transaction(u, c, "canhan")))
    app.add_handler(CommandHandler("tietkiem", lambda u, c: handle_transaction(u, c, "tietkiem")))
    app.add_handler(CommandHandler("dautu", lambda u, c: handle_transaction(u, c, "dautu")))
    app.add_handler(CommandHandler("phatsinh", lambda u, c: handle_transaction(u, c, "phatsinh")))
    app.add_handler(CommandHandler("lichsu", lichsu))
    app.add_handler(CommandHandler("down", down))
    app.add_handler(CommandHandler("dutoan", dutoan))
    app.add_handler(CommandHandler("thongke", thongke))
    app.add_handler(CommandHandler("muctieu", set_goal))
    app.add_handler(CommandHandler("cauhinh_canhbao", configure_overspending_alert))
    app.add_handler(CommandHandler("xem_muctieu", xem_muctieu))
    app.add_handler(CommandHandler("xoa_muctieu", xoa_muctieu))
    app.add_handler(CommandHandler("capnhat_muctieu", capnhat_muctieu))
    app.run_polling()

if __name__ == '__main__':
    main()

































































































