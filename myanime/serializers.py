from django.db import transaction
from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password as django_validate_password
from .models import AnimeTitle, Genre, Episode, Franchise, UserAnimeList, EpisodeHistory, Profile
from django.core.exceptions import ValidationError as DjangoValidationError

User = get_user_model()
username_field = User._meta.get_field('username')

class RegisterSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        max_length=username_field.max_length,
        validators=username_field.validators,
    )
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    password = serializers.CharField(write_only=True, min_length=8)
    password2 = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ['username', 'email', 'password', 'password2']

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Это имя уже занято.")
        return value

    def validate_email(self, value):
        if not value:
            return ""
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Пользователь с таким email уже зарегистрирован.")
        return email

    def validate(self, data):
        if data['password'] != data['password2']:
            raise serializers.ValidationError({"password2": "Пароли не совпадают."})

        user = User(
            username=data.get('username', ''),
            email=data.get('email', ''),
        )
        try:
            django_validate_password(data['password'], user=user)
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password": list(e.messages)})

        return data

    def create(self, validated_data):
        validated_data.pop('password2')
        return User.objects.create_user(**validated_data)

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

    class Meta:
        model = AnimeTitle
        fields = [
            'id', 'code', 'name_ru', 'name_en', 'description',
            'poster_path', 'year', 'kind', 'kind_ru', 'updated_at',
            'shikimori_id', 'genres', 'episodes', 'franchise_name',
            'franchise_releases'
        ]

    def get_franchise_releases(self, obj):
        if obj.franchise:
            releases = (
                obj.franchise.releases
                .exclude(id=obj.id)
                .prefetch_related('genres')
                .order_by('franchise_order', 'updated_at'))
            return AnimeTitleListSerializer(releases, many=True).data
        return []



class UserAnimeListSerializer(serializers.ModelSerializer):
    anime = AnimeTitleListSerializer(read_only=True)
    anime_code = serializers.CharField(write_only=True)

    class Meta:
        model = UserAnimeList
        fields = ['id', 'anime', 'anime_code', 'status', 'updated_at']
        read_only_fields = ['id', 'updated_at']

    def create(self, validated_data):
        user = validated_data.pop('user')
        anime_code = validated_data.pop('anime_code')
        status_value = validated_data.get('status')

        try:
            anime = AnimeTitle.objects.get(code=anime_code)
        except AnimeTitle.DoesNotExist:
            raise serializers.ValidationError({"anime_code": "Аниме с таким кодом не найдено."})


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
    username = serializers.CharField(
        source='user.username',
        max_length=User._meta.get_field('username').max_length,
        validators=User._meta.get_field('username').validators,
    )
    email = serializers.EmailField(
        source='user.email',
        required=False,
        allow_blank=True,
        allow_null=True,
    )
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

    def validate_username(self, value):
        qs = User.objects.filter(username__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.user.pk)
        if qs.exists():
            raise serializers.ValidationError("Это имя уже занято")
        return value

    def validate_email(self, value):
        if not value:
            return ""
        email = value.strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.instance:
            qs = qs.exclude(pk=self.instance.user.pk)
        if qs.exists():
            raise serializers.ValidationError("Этот email уже используется")
        return email

    def update(self, instance, validated_data):
        user_data = validated_data.pop('user', {})
        with transaction.atomic():
            if user_data:
                user = instance.user
                for attr, value in user_data.items():
                    setattr(user, attr, value)
                user.save(update_fields=list(user_data.keys()))
            return super().update(instance, validated_data)


class EpisodeHistorySerializer(serializers.ModelSerializer):
    anime = AnimeTitleListSerializer(source='episode.anime', read_only=True)
    episode_id = serializers.IntegerField(source='episode.id', read_only=True)
    episode_ordinal = serializers.IntegerField(source='episode.ordinal', read_only=True)

    class Meta:
        model = EpisodeHistory
        fields = ['episode_id', 'episode_ordinal', 'anime', 'timestamp', 'updated_at']
