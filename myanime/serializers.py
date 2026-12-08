from rest_framework import serializers
from .models import AnimeTitle, Genre, Episode, Franchise, UserAnimeList, EpisodeHistory, Profile
from django.contrib.auth.models import User

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    password2 = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ['username', 'email', 'password', 'password2']

    def validate(self, data):
        if data['password'] != data['password2']:
            raise serializers.ValidationError({"password2": "Пароли не совпадают."})
        return data

    def create(self, validated_data):
        validated_data.pop('password2')
        user = User.objects.create_user(**validated_data)
        return user

class GenreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Genre
        fields = ['id', 'name']

class EpisodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Episode
        fields = [
            'id', 'ordinal', 'hls_480', 'hls_720', 'hls_1080',
            'skip_op_start', 'skip_op_end', 'skip_ed_start', 'skip_ed_end'
        ]

class AnimeTitleListSerializer(serializers.ModelSerializer):
    genres = GenreSerializer(many=True, read_only=True)

    class Meta:
        model = AnimeTitle
        fields = [
            'id', 'code', 'name_ru', 'name_en', 'poster_path',
            'year', 'kind_ru', 'genres', 'updated_at'
        ]

class AnimeTitleDetailSerializer(serializers.ModelSerializer):
    genres = GenreSerializer(many=True, read_only=True)
    episodes = EpisodeSerializer(many=True, read_only=True) # Джанго сам достанет серии по related_name='episodes'
    franchise_releases = serializers.SerializerMethodField()
    franchise_name = serializers.CharField(source='franchise.name', read_only=True, allow_null=True)
    similar_anime = serializers.SerializerMethodField()

    class Meta:
        model = AnimeTitle
        fields = '__all__'

    def get_franchise_releases(self, obj):
        if obj.franchise:
            releases = obj.franchise.releases.exclude(id=obj.id).order_by('franchise_order', 'updated_at')
            return AnimeTitleListSerializer(releases, many=True).data
        return []

    def get_similar_anime(self, obj):
        from django.db.models import Count
        anime_genres = obj.genres.all()
        similar = AnimeTitle.objects.filter(genres__in=anime_genres) \
            .exclude(id=obj.id) \
            .annotate(same_genres=Count('genres')) \
            .order_by('-same_genres', '-updated_at') \
            .distinct()[:6]
        return AnimeTitleListSerializer(similar, many=True).data


class UserAnimeListSerializer(serializers.ModelSerializer):
    anime = AnimeTitleListSerializer(read_only=True)
    anime_code = serializers.CharField(write_only=True)

    class Meta:
        model = UserAnimeList
        fields = ['id', 'anime', 'anime_code', 'status', 'updated_at']
        read_only_fields = ['id', 'updated_at']

    def create(self, validated_data):
        user = self.context['request'].user
        anime_code = validated_data.pop('anime_code')
        status_value = validated_data.get('status')

        try:
            anime = AnimeTitle.objects.get(code=anime_code)
        except AnimeTitle.DoesNotExist:
            raise serializers.ValidationError({"anime_code": "Аниме с таким кодом не найдено."})

        if not status_value or status_value == 'none':
            UserAnimeList.objects.filter(user=user, anime=anime).delete()
            return UserAnimeList(user=user, anime=anime, status='none')

        user_anime, created = UserAnimeList.objects.update_or_create(
            user=user,
            anime=anime,
            defaults={'status': status_value}
        )
        return user_anime

    def update(self, instance, validated_data):
        validated_data.pop('anime_code', None)
        instance.status = validated_data.get('status', instance.status)
        instance.save()
        return instance


class ProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    email = serializers.CharField(source='user.email', read_only=True)
    has_telegram = serializers.SerializerMethodField()

    class Meta:
        model = Profile
        fields = [
            'username', 'email', 'avatar', 'bio',
            'auto_next', 'auto_skip_intro', 'default_quality',
            'dark_theme', 'accent_color', 'backdrop_blur',
            'has_telegram',
        ]

    def get_has_telegram(self, obj):
        return bool(obj.telegram_id)


class EpisodeHistorySerializer(serializers.ModelSerializer):
    anime = AnimeTitleListSerializer(source='episode.anime', read_only=True)
    episode_id = serializers.IntegerField(source='episode.id', read_only=True)
    episode_ordinal = serializers.IntegerField(source='episode.ordinal', read_only=True)

    class Meta:
        model = EpisodeHistory
        fields = ['episode_id', 'episode_ordinal', 'anime', 'timestamp', 'updated_at']
