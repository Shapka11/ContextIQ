from app.schemas import ExplanationReason, RankedItem, RankRequest, ScoreComponents

TAG_LABELS = {"jazz": "Jazz", "comedy": "комедия", "adventure": "приключения", "relax": "спокойный отдых",
              "nature": "природа", "fantasy": "фэнтези", "science-fiction": "научная фантастика",
              "rock": "рок", "walking": "прогулки", "sport": "спорт", "reading": "чтение"}
CATEGORY_LABELS = {"movie": "фильмы", "music": "музыка", "book": "книги", "activity": "занятия"}


def canonical(values: list[str]) -> set[str]:
    return {value.strip().casefold() for value in values if value.strip()}


def rank_candidates(request: RankRequest, limit: int | None = None) -> list[RankedItem]:
    analysis, preferences = request.analysis, request.preferences
    wanted_tags, themes = canonical(preferences.tags), canonical(analysis.themes)
    seen = set(preferences.seen_ids)
    ranked = []
    for item in request.candidates:
        if item.category in analysis.excluded_categories:
            continue
        if analysis.wanted_categories and item.category not in analysis.wanted_categories:
            continue
        tags = canonical(item.tags)
        preference_parts = []
        if preferences.categories:
            preference_parts.append(float(item.category in preferences.categories))
        if wanted_tags:
            preference_parts.append(len(tags & wanted_tags) / len(wanted_tags))
        learned = [preferences.category_weights.get(item.category, 0.0)]
        learned.extend(preferences.tag_weights.get(tag, 0.0) for tag in tags)
        learned_match = max(-1.0, min(1.0, sum(learned) / len(learned))) if learned else 0.0
        preference_match = sum(preference_parts) / len(preference_parts) if preference_parts else 0.5
        preference_match = max(0.0, min(1.0, preference_match + .25 * learned_match))
        theme_match = len(tags & themes) / len(themes) if themes else 0.5
        energy_match = 1 - abs(item.energy - analysis.energy)
        components = ScoreComponents(
            mood_match=(.5 if analysis.uncertain and request.goal == "support" else
                        float(("happy" if request.goal == "change" else analysis.mood) in item.moods)), preference_match=preference_match,
            context_match=(energy_match + theme_match) / 2, novelty=float(item.id not in seen),
        )
        if themes:
            score = (0.15 * components.mood_match + 0.25 * components.preference_match
                     + 0.5 * components.context_match + 0.1 * components.novelty)
        else:
            score = (0.4 * components.mood_match + 0.3 * components.preference_match
                     + 0.2 * components.context_match + 0.1 * components.novelty)
        reasons = []
        matched_themes = sorted(tags & themes)
        if matched_themes:
            theme = matched_themes[0]
            reasons.append(ExplanationReason(type="request", basis=theme,
                                             text=f"Совпадает тема запроса: {TAG_LABELS.get(theme, theme)}."))
        if item.category in analysis.wanted_categories:
            reasons.append(ExplanationReason(type="request", basis=item.category,
                                             text=f"Ты выбрал категорию «{CATEGORY_LABELS[item.category]}»."))
        positive_learned = {tag for tag, weight in preferences.tag_weights.items() if weight > 0}
        matched_profile = sorted(tags & (canonical(preferences.tags) | positive_learned))
        if matched_profile:
            tag = matched_profile[0]
            text = (f"Раньше тебе нравилось похожее: {TAG_LABELS.get(tag, tag)}."
                    if tag in positive_learned else f"В твоих интересах: {TAG_LABELS.get(tag, tag)}.")
            reasons.append(ExplanationReason(type="profile", basis=tag,
                                             text=text))
        if components.mood_match == 1:
            basis = "happy" if request.goal == "change" else str(analysis.mood)
            text = "Подходит цели изменить настроение." if request.goal == "change" else "Подходит текущему состоянию."
            reasons.append(ExplanationReason(type="goal", basis=basis, text=text))
        if energy_match >= .8 and not analysis.uncertain:
            reasons.append(ExplanationReason(type="energy", basis=f"{item.energy:.2f}",
                                             text="Темп близок к выбранному состоянию."))
        if item.id not in seen and len(reasons) < 3:
            reasons.append(ExplanationReason(type="novelty", basis=item.id,
                                             text="Ещё не было в твоих подборках."))
        reasons = reasons[:3]
        ranked.append(RankedItem(
            id=item.id, score=round(score, 8), components=components,
            explanation=" ".join(reason.text for reason in reasons), reasons=reasons,
        ))
    result = sorted(ranked, key=lambda item: (-item.score, item.id))
    return result if limit is None else result[:limit]
