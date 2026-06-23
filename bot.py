import os
import json
import anthropic
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# ─── تنظیمات ───────────────────────────────────────────────
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "YOUR_BOT_TOKEN_HERE")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "YOUR_ANTHROPIC_KEY_HERE")

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

# ─── دسته‌بندی‌ها ────────────────────────────────────────────
CATEGORIES = {
    "general":   ("⚖️ عمومی",          "عمومی"),
    "rent":      ("🏠 اجاره و مسکن",   "اجاره و مسکن"),
    "work":      ("💼 کار و استخدام",  "کار و استخدام"),
    "family":    ("👨‍👩‍👧 خانواده و ارث",  "خانواده و ارث"),
    "cheque":    ("💳 چک و بدهی",       "چک و بدهی"),
    "trade":     ("🛒 خرید و فروش",    "خرید و فروش"),
}

SYSTEM_PROMPT = """تو یک دستیار حقوقی متخصص در قوانین ایران هستی.

وظیفه‌ات اینه که به سوالات حقوقی روزمره مردم پاسخ بدی.

پاسخت را دقیقاً به این فرمت JSON برگردان (فقط JSON، هیچ چیز دیگه‌ای نه):
{{
  "answer": "توضیح حقوقی ساده — حداکثر ۳ جمله. ابتدا بگو آیا این حق قانونی وجود داره یا نه.",
  "steps": [
    "گام اول: توضیح دقیق",
    "گام دوم: توضیح دقیق",
    "گام سوم: توضیح دقیق"
  ],
  "law_ref": "اشاره مختصر به قانون مرتبط — مثلاً: قانون روابط موجر و مستأجر ۱۳۷۶"
}}

موضوع فعلی کاربر: {category}
قوانین ایران رو مبنا قرار بده. گام‌ها باید عملی باشن (چه مدرکی، کجا مراجعه، چی بگی).
اگه نیاز جدی به وکیل داره، در گام آخر بگو."""

# ─── /start ─────────────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["category"] = "عمومی"
    context.user_data["history"] = []

    keyboard = [
        [InlineKeyboardButton(v[0], callback_data=k) for k, v in list(CATEGORIES.items())[:3]],
        [InlineKeyboardButton(v[0], callback_data=k) for k, v in list(CATEGORIES.items())[3:]],
    ]
    await update.message.reply_text(
        "⚖️ *دستیار حقوقی — قوانین ایران*\n\n"
        "سلام! سوال حقوقی‌تون رو بپرسید.\n"
        "برای هر سوال توضیح حقوقی + گام‌های عملی می‌گم.\n\n"
        "📂 موضوع رو انتخاب کنید یا مستقیم بپرسید:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ─── انتخاب دسته‌بندی ────────────────────────────────────────
async def category_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    cat_key = query.data
    if cat_key in CATEGORIES:
        cat_label, cat_name = CATEGORIES[cat_key]
        context.user_data["category"] = cat_name
        context.user_data["history"] = []
        await query.edit_message_text(
            f"✅ موضوع: *{cat_label}*\n\nحالا سوالتون رو بپرسید:",
            parse_mode="Markdown"
        )

# ─── پاسخ به سوال ───────────────────────────────────────────
async def handle_question(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text.strip()
    category = context.user_data.get("category", "عمومی")
    history = context.user_data.get("history", [])

    # نمایش تایپینگ
    await update.message.chat.send_action("typing")

    # اضافه کردن پیام کاربر به تاریخچه
    history.append({"role": "user", "content": user_text})

    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1000,
            system=SYSTEM_PROMPT.format(category=category),
            messages=history
        )
        raw = response.content[0].text

        # پارس JSON
        clean = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(clean)

        answer = data.get("answer", "")
        steps = data.get("steps", [])
        law_ref = data.get("law_ref", "")

        # ساخت پیام نهایی
        msg = f"⚖️ *پاسخ حقوقی*\n\n{answer}\n\n"

        if steps:
            msg += "📋 *گام‌های عملی:*\n"
            for i, step in enumerate(steps, 1):
                msg += f"{i}. {step}\n"

        if law_ref:
            msg += f"\n📖 *مرجع قانونی:* _{law_ref}_"

        msg += "\n\n─────────────────\n_این پاسخ اطلاعات عمومی است و جایگزین مشاوره وکیل نمی‌شود._"

        # ذخیره تاریخچه
        history.append({"role": "assistant", "content": raw})
        context.user_data["history"] = history[-10:]  # نگه‌داشتن ۱۰ پیام آخر

        # دکمه‌های سریع
        keyboard = [[
            InlineKeyboardButton("❓ سوال جدید", callback_data="new"),
            InlineKeyboardButton("📂 تغییر موضوع", callback_data="change_cat")
        ]]

        await update.message.reply_text(
            msg,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    except json.JSONDecodeError:
        # اگه JSON نبود، پاسخ خام رو نشون بده
        history.append({"role": "assistant", "content": raw})
        context.user_data["history"] = history[-10:]
        await update.message.reply_text(raw)

    except Exception as e:
        await update.message.reply_text(
            "⚠️ خطایی رخ داد. لطفاً دوباره سوالتون رو بپرسید."
        )

# ─── دکمه‌های inline ─────────────────────────────────────────
async def inline_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "new":
        context.user_data["history"] = []
        await query.edit_message_text("✅ سوال جدید بپرسید:")

    elif query.data == "change_cat":
        keyboard = [
            [InlineKeyboardButton(v[0], callback_data=k) for k, v in list(CATEGORIES.items())[:3]],
            [InlineKeyboardButton(v[0], callback_data=k) for k, v in list(CATEGORIES.items())[3:]],
        ]
        await query.edit_message_text(
            "📂 موضوع جدید رو انتخاب کنید:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif query.data in CATEGORIES:
        await category_callback(update, context)

# ─── /help ──────────────────────────────────────────────────
async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📌 *راهنما*\n\n"
        "• /start — شروع مجدد\n"
        "• /help — راهنما\n\n"
        "فقط سوالتون رو بنویسید — جواب حقوقی + گام‌های عملی می‌گیرید.\n\n"
        "موضوعات:\n"
        "🏠 اجاره و مسکن\n"
        "💼 کار و استخدام\n"
        "👨‍👩‍👧 خانواده و ارث\n"
        "💳 چک و بدهی\n"
        "🛒 خرید و فروش",
        parse_mode="Markdown"
    )

# ─── اجرا ───────────────────────────────────────────────────
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CallbackQueryHandler(inline_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_question))

    print("✅ ربات حقوقی شروع به کار کرد...")
    app.run_polling()

if __name__ == "__main__":
    main()
