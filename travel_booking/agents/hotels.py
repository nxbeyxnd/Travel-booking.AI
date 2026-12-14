"""Исполнитель поиска проживания."""
from ..tools.hotels import search_hotels


def find(request, provider):
    """Получить и проверить предложения провайдера."""
    return search_hotels(request, provider.hotels(request))
