import logging
import os
import django
import telebot
from decouple import config

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from django.db import close_old_connections
from myanime.models import Profile

BOT_TOKEN = config('TG_BOT_TOKEN')
bot = telebot.TeleBot(BOT_TOKEN)

os.makedirs('logs', exist_ok=True)
bot_logger = logging.getLogger('tg_bot')
bot_logger.setLevel(logging.INFO)

bot_handler = logging.FileHandler(os.path.join('logs', 'bot.log'), encoding='utf-8')
bot_handler.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s'))
bot_logger.addHandler(bot_handler)
bot_logger.addHandler(logging.StreamHandler())


@bot.message_handler(commands=['start'])
def send_welcome(message):
    close_old_connections()
    args = message.text.split(maxsplit=1)

    if len(args) < 2 or not args[1].strip():
        bot.send_message(message.chat.id, "Просто так меня запускать не надо. Зайди в настройки на сайте!")
        return

    token = args[1].strip()
    chat_id = message.chat.id

    profile = Profile.objects.select_related('user').filter(tg_auth_token=token).first()
    if not profile:
        bot.send_message(chat_id, "❌ Ссылка недействительна или устарела. Запроси новую в настройках на сайте.")
        return

    if Profile.objects.filter(telegram_id=chat_id).exclude(pk=profile.pk).exists():
        bot.send_message(chat_id, "⚠️ Этот Telegram уже привязан к другому аккаунту. Сначала отвяжи его в настройках.")
        return

    profile.telegram_id = chat_id
    profile.tg_auth_token = None
    profile.save(update_fields=['telegram_id', 'tg_auth_token'])

    bot_logger.info("Telegram %s привязан к пользователю %s", chat_id, profile.user.username)
    bot.send_message(chat_id, f"✅ Telegram привязан к аккаунту <b>{profile.user.username}</b>!", parse_mode='HTML')


bot_logger.info("Бот запущен...")
bot.polling(non_stop=True, timeout=90, long_polling_timeout=90)