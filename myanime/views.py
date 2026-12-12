import html
import logging
import secrets
from django.contrib.auth import update_session_auth_hash

from django.contrib.auth.decorators import login_required
from django.db.models import Q, Count, Sum
from django.shortcuts import redirect, get_object_or_404
from django.core.cache import cache
from django.db.models.functions import ExtractHour
from anime_parsers_ru import KodikParser
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import AnimeTitle, Episode, EpisodeHistory, UserAnimeList, Profile, Subscription, WatchLog
from rest_framework import viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.decorators import api_view, permission_classes, action, parser_classes
from rest_framework.response import Response
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework import status

from .serializers import (
    AnimeTitleListSerializer, AnimeTitleDetailSerializer, UserAnimeListSerializer,
    ProfileSerializer, EpisodeHistorySerializer, RegisterSerializer,
    PasswordChangeSerializer, PasswordResetRequestSerializer, PasswordResetConfirmSerializer,
    AnimeTitleSliderSerializer, CustomTokenObtainPairSerializer)
from myanime.telegram_client import send_message
from django.conf import settings

logger = logging.getLogger(__name__)


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

# Create your views here.
def send_subscription_confirmation(chat_id, anime):
    base_url = settings.FRONTEND_URL.rstrip('/')
    anime_link = f"{base_url}/anime/{anime.code}"
    safe_title = html.escape(anime.name_ru)

    message = (
        f"🔔 <b>Подписка оформлена!</b>\n\n"
        f"Вы успешно подписались на обновления:\n"
        f"📺 <b>{safe_title}</b>\n\n"
        f"Бот пришлет уведомление, как только выйдет новая серия."
    )

    keyboard = {
        "inline_keyboard": [
            [
                {"text": "🎬 Открыть на сайте", "url": anime_link}
            ]
        ]
    }

    send_message(chat_id, message, reply_markup=keyboard)


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": "Пароль успешно изменён."}, status=status.HTTP_200_OK)


class TelegramLinkView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        profile, _ = Profile.objects.get_or_create(user=request.user)
        token = secrets.token_urlsafe(24)
        profile.tg_auth_token = token
        profile.save(update_fields=['tg_auth_token'])

        url = f"https://t.me/{settings.TG_BOT_USERNAME}?start={token}"
        return Response({"url": url}, status=status.HTTP_200_OK)

    def delete(self, request):
        profile, _ = Profile.objects.get_or_create(user=request.user)
        profile.telegram_id = None
        profile.tg_auth_token = None
        profile.save(update_fields=['telegram_id', 'tg_auth_token'])
        return Response({"detail": "Telegram отвязан."}, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {"detail": "Если аккаунт существует и к нему привязан Telegram, мы отправили ссылку для сброса пароля."},
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": "Пароль успешно обновлён."}, status=status.HTTP_200_OK)


# 2. API (Считает тяжелую статистику)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def wrapped_data_api(request):
    """
    GET /api/v1/wrapped/
    Считает и кэширует статистику просмотров пользователя.
    """
    user = request.user
    cache_key = f'wrapped_stats_{user.id}'

    if not WatchLog.objects.filter(user=user).exists():
        return Response({'detail': 'No data found'}, status=status.HTTP_404_NOT_FOUND)

    data = cache.get(cache_key)
    if data:
        return Response(data)

    total_seconds = WatchLog.objects.filter(user=user) \
                        .aggregate(Sum('seconds_watched'))['seconds_watched__sum'] or 0
    total_hours = round(total_seconds / 3600, 1)
    total_days = round(total_hours / 24, 1)

    hours_qs = WatchLog.objects.filter(user=user) \
        .annotate(hour=ExtractHour('timestamp')) \
        .values('hour') \
        .annotate(count=Count('id')) \
        .order_by('hour')

    hours_dict = {h: 0 for h in range(24)}
    for entry in hours_qs:
        hours_dict[entry['hour']] = entry['count']

    night_activity = sum(hours_dict[h] for h in [23, 0, 1, 2, 3, 4])
    day_activity = sum(hours_dict.values()) - night_activity
    is_owl = night_activity > (day_activity * 0.3)

    genres_qs = WatchLog.objects.filter(user=user) \
        .values('anime__genres__name') \
        .annotate(total=Count('id')) \
        .order_by('-total')[:5]

    top_anime_qs = WatchLog.objects.filter(user=user) \
        .values('anime__name_ru', 'anime__poster_path') \
        .annotate(total=Count('id')) \
        .order_by('-total').first()

    data = {
        'total_hours': total_hours,
        'total_days': total_days,
        'is_owl': is_owl,
        'top_anime_title': top_anime_qs['anime__name_ru'] if top_anime_qs else None,
        'top_anime_poster': top_anime_qs['anime__poster_path'] if top_anime_qs else None,
        'chart_hours_labels': [f"{h:02d}:00" for h in range(24)],
        'chart_hours_data': list(hours_dict.values()),
        'chart_genres_labels': [item['anime__genres__name'] for item in genres_qs],
        'chart_genres_data': [item['total'] for item in genres_qs],
    }

    cache.set(cache_key, data, 86400)
    return Response(data)


# kodik_parser = KodikParser(validate_token=False)

# Прячем экземпляр сюда
_kodik_parser_instance = None

def get_kodik_parser():
    """Возвращает парсер, создавая его только при первом вызове"""
    global _kodik_parser_instance
    if _kodik_parser_instance is None:
        # Если Kodik недоступен, ошибка выскочит здесь, но сервер уже будет работать
        _kodik_parser_instance = KodikParser(validate_token=False)
    return _kodik_parser_instance

ALLOWED_QUALITIES = {360, 480, 720, 1080}


@api_view(['GET'])
@permission_classes([AllowAny])
def kodik_link(request, slug):
    try:
        episode_num = int(request.query_params.get('episode', 1))
        requested_quality = int(request.query_params.get('quality', 720))
    except (ValueError, TypeError):
        return Response(
            {'detail': 'Параметры episode и quality должны быть целыми числами.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if episode_num < 1:
        return Response(
            {'detail': 'Номер серии должен быть не меньше 1.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if requested_quality not in ALLOWED_QUALITIES:
        return Response(
            {'detail': f'Недопустимое качество. Допустимые значения: {sorted(ALLOWED_QUALITIES)}'},
            status=status.HTTP_400_BAD_REQUEST
        )
    translation_id = request.query_params.get('translation', '0')

    anime = get_object_or_404(AnimeTitle, code=slug)
    if not anime.shikimori_id:
        return Response({'detail': 'No Shikimori ID linked'}, status=status.HTTP_404_NOT_FOUND)

    cache_key = f"kodik_stream_{anime.shikimori_id}_ep_{episode_num}_q_{requested_quality}_tr_{translation_id}"
    cached_url = cache.get(cache_key)
    if cached_url:
        return Response({'url': cached_url, 'source': 'cache'})
    try:
        link = get_kodik_parser().get_m3u8_playlist_link(
            id=str(anime.shikimori_id),
            id_type="shikimori",
            seria_num=episode_num,
            translation_id=translation_id,
            quality=requested_quality,
        )
        if link:
            if link.startswith('//'):
                link = 'https:' + link
            cache.set(cache_key, link, timeout=7200)
            return Response({'url': link, 'source': 'api', 'quality': requested_quality})

        return Response({'detail': 'Video not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        logger.warning("Kodik link error: %s", type(e).__name__)
        return Response({'detail': 'Kodik недоступен'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


@api_view(['GET'])
@permission_classes([AllowAny])
def kodik_translations(request, slug):
    anime = get_object_or_404(AnimeTitle, code=slug)
    if not anime.shikimori_id:
        return Response({'translations': [], 'series_count': 0})

    cache_key = f"kodik_trans_{anime.shikimori_id}"
    cached = cache.get(cache_key)
    if cached:
        return Response(cached)
    try:
        info = get_kodik_parser().get_info(id=str(anime.shikimori_id), id_type="shikimori")
        if info:
            data = {
                'translations': info.get('translations', []),
                'series_count': info.get('series_count', 1),
            }
            cache.set(cache_key, data, timeout=43200)
            return Response(data)
        return Response({'translations': [], 'series_count': 0})
    except Exception as e:
        logger.warning("Kodik translations error: %s", type(e).__name__)
        return Response({'translations': [], 'series_count': 0})


#               ---------API`s DRF-------
class AnimeStandardPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class AnimeTitleViewSet(viewsets.ReadOnlyModelViewSet):
    pagination_class = AnimeStandardPagination
    lookup_field = 'code'
    permission_classes = [AllowAny]

    def get_queryset(self):
        queryset = AnimeTitle.objects.prefetch_related('genres').order_by('-updated_at')
        if self.action == 'retrieve':
            queryset = queryset.select_related('franchise').prefetch_related('episodes')
        query = self.request.query_params.get('q')
        if query:
            queryset = queryset.filter(
                Q(name_ru__icontains=query) | Q(name_en__icontains=query)
            )
        return queryset

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return AnimeTitleDetailSerializer
        return AnimeTitleListSerializer

    @action(detail=True, methods=['get'])
    def similar(self, request, *args, **kwargs):
        code = kwargs[self.lookup_field]
        cache_key = f'anime_similar:{code}'

        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return Response(cached_data)
        obj = self.get_object()
        genre_ids = [g.id for g in obj.genres.all()]
        if not genre_ids:
            cache.set(cache_key, [], timeout=60 * 60)
            return Response([])

        similar_qs = (AnimeTitle.objects.filter(genres__in=genre_ids)
            .exclude(id=obj.id)
            .annotate(same_genres=Count('genres'))
            .prefetch_related('genres')
            .order_by('-same_genres', '-updated_at')[:6]
        )
        data = AnimeTitleListSerializer(
            similar_qs,
            many=True,
            context=self.get_serializer_context()
        ).data
        cache.set(cache_key, data, timeout=60 * 60)
        return Response(data)

    @action(detail=False, methods=['get'])
    def slider(self, request, *args, **kwargs):
        def fetch_slider_data():
            qs = (
                AnimeTitle.objects
                .exclude(
                    Q(poster_path__isnull=True)
                    | Q(poster_path='')
                    | Q(poster_path__contains='missing_original')
                    | Q(description__isnull=True)
                    | Q(description__in=['', 'Нет описания'])
                )
                .prefetch_related('genres')
                .order_by('-updated_at')[:5]
            )
            return AnimeTitleSliderSerializer(
                qs,
                many=True,
                context=self.get_serializer_context(),
            ).data

        data = cache.get_or_set('anime_slider', fetch_slider_data, timeout=60 * 3)
        return Response(data)


class UserLibraryViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = UserAnimeListSerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        return UserAnimeList.objects.filter(user=self.request.user).select_related('anime')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def profile_view(request):
    profile, _ = Profile.objects.select_related('user').get_or_create(user=request.user)

    if request.method == 'GET':
        serializer = ProfileSerializer(profile, context={'request': request})
        return Response(serializer.data)

    serializer = ProfileSerializer(
        profile,
        data=request.data,
        partial=True,
        context={'request': request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def history_view(request):
    raw = EpisodeHistory.objects.filter(user=request.user) \
        .select_related('episode__anime') \
        .order_by('-updated_at')[:100]

    unique, seen = [], set()
    for item in raw:
        anime_id = item.episode.anime_id
        if anime_id not in seen:
            unique.append(item)
            seen.add(anime_id)
        if len(unique) == 20:
            break

    return Response(EpisodeHistorySerializer(unique, many=True).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def save_progress(request):
    """
    POST /api/v1/save-progress/
    Body: { "episode_id": 1, "time": 123 }
    """
    raw_episode_id = request.data.get('episode_id')
    raw_time = request.data.get('time')

    if raw_episode_id is None or raw_time is None:
        return Response(
            {'detail': 'Отсутствуют обязательные поля episode_id или time'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        episode_id = int(raw_episode_id)
        current_time = int(raw_time)
    except (ValueError, TypeError):
        return Response(
            {'detail': 'Параметры episode_id и time должны быть целыми числами.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if current_time < 0 or episode_id < 1:
        return Response(
            {'detail': 'Параметр time не может быть отрицательным, а episode_id должен быть больше 0.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        episode = Episode.objects.select_related('anime').get(id=episode_id)
    except Episode.DoesNotExist:
        return Response({'detail': 'Episode not found'}, status=status.HTTP_404_NOT_FOUND)

    try:
        history, created = EpisodeHistory.objects.get_or_create(
            user=request.user,
            episode=episode,
            defaults={'timestamp': current_time}
        )
        if not created:
            diff = current_time - history.timestamp
            if 0 < diff < 300:
                WatchLog.objects.create(
                    user=request.user,
                    anime=episode.anime,
                    episode_number=episode.ordinal,
                    seconds_watched=diff
                )
            history.timestamp = current_time
            history.save()

        return Response({'status': 'ok'})
    except Exception:
        logger.exception("Save progress failed")
        return Response(
            {'detail': 'Ошибка при сохранении прогресса'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def toggle_subscription(request):
    anime_code = request.data.get('anime_slug')
    profile = getattr(request.user, 'profile', None)

    if not profile or not profile.telegram_id:
        return Response(
            {'detail': 'Сначала привяжите Telegram в настройках!'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        anime = AnimeTitle.objects.get(code=anime_code)
    except AnimeTitle.DoesNotExist:
        return Response({'detail': 'Аниме не найдено'}, status=status.HTTP_404_NOT_FOUND)

    sub, created = Subscription.objects.get_or_create(user=request.user, anime=anime)
    if not created:
        sub.delete()
        return Response({'status': 'unsubscribed'})

    send_subscription_confirmation(profile.telegram_id, anime)
    return Response({'status': 'subscribed'}, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def my_subscriptions(request):
    subs = Subscription.objects.filter(user=request.user).select_related('anime')
    anime_list = [s.anime for s in subs]
    return Response(AnimeTitleListSerializer(anime_list, many=True).data)


@api_view(['POST'])
@permission_classes([AllowAny])
def register_view(request):
    serializer = RegisterSerializer(data=request.data)
    if serializer.is_valid():
        user = serializer.save()
        # Сразу возвращаем токены, чтобы React не делал лишний запрос на логин
        refresh = RefreshToken.for_user(user)
        return Response({
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def anime_user_data(request, slug):
    anime = get_object_or_404(AnimeTitle, code=slug)
    entry = UserAnimeList.objects.filter(user=request.user, anime=anime).first()

    is_subscribed = Subscription.objects.filter(
        user=request.user, anime=anime
    ).exists()

    last_history = EpisodeHistory.objects.filter(
        user=request.user, episode__anime=anime
    ).select_related('episode').order_by('-updated_at').first()

    return Response({
        'user_status': entry.status if entry else None,
        'library_id': entry.id if entry else None,
        'is_subscribed': is_subscribed,
        'last_episode_id': last_history.episode.id if last_history else None,
        'last_episode_ordinal': last_history.episode.ordinal if last_history else None,
        'last_timestamp': last_history.timestamp if last_history else 0,
    })
