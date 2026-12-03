import { useState } from 'react'
import { Check, Plus, Save } from 'lucide-react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { profileApi } from '../../api'
import type { Category, Profile } from '../../types/api'
import { sessionStore } from '../../lib/session'
import { categories, cn, tagLabel } from '../../lib/utils'
import { Button } from '../ui/button'
import { ErrorState } from '../ui/states'
const groups = [
  {
    id: 'music',
    title: 'Музыка, которая откликается',
    caption: '01 / МУЗЫКА',
    tags: ['ambient', 'rock', 'jazz', 'classical'],
  },
  {
    id: 'stories',
    title: 'Истории, в которые хочется погрузиться',
    caption: '02 / КИНО И КНИГИ',
    tags: ['animation', 'adventure', 'fantasy', 'science-fiction', 'comedy'],
  },
  {
    id: 'activities',
    title: 'Чем любишь заниматься?',
    caption: '03 / АКТИВНОСТИ',
    tags: ['walking', 'drawing', 'sport', 'reading', 'photography', 'social'],
  },
  {
    id: 'interests',
    title: 'Что тебя вдохновляет?',
    caption: '04 / ИНТЕРЕСЫ',
    tags: ['nature', 'space', 'science', 'spider-man', 'relax'],
  },
]
const known = groups.flatMap((group) => group.tags)

export function PreferenceForm({
  profile,
  onSaved,
  onboarding = false,
}: {
  profile?: Profile
  onSaved?: () => void
  onboarding?: boolean
}) {
  const [favorite, setFavorite] = useState(profile?.favoriteGenres ?? [])
  const [disliked, setDisliked] = useState(profile?.dislikedGenres ?? [])
  const [selectedCategories, setCategories] = useState<Category[]>(
    profile?.favoriteCategories ?? [],
  )
  const [custom, setCustom] = useState('')
  const [customGroup, setCustomGroup] = useState<string>()
  const [customOptions, setCustomOptions] = useState<Record<string, string>>(() => ({
    ...Object.fromEntries(
      [...favorite, ...disliked].filter((tag) => !known.includes(tag)).map((tag) => [tag, 'interests']),
    ),
    ...sessionStore.get()?.customOptions,
  }))
  const client = useQueryClient()
  const save = useMutation({
    mutationFn: ({
      favoriteGenres,
    }: {
      favoriteGenres: string[]
      options: Record<string, string>
    }) =>
      profileApi.patch({
        favoriteGenres,
        dislikedGenres: disliked.filter((tag) => !favoriteGenres.includes(tag)),
        favoriteCategories: selectedCategories,
      }),
    onSuccess: (response, { options }) => {
      client.setQueryData(['profile'], response)
      toast.success('Предпочтения сохранены')
      rememberOptions(options, response.userId)
      onSaved?.()
    },
  })
  function rememberOptions(options: Record<string, string>, userId?: string) {
    const session = sessionStore.get()
    if (!session || (userId && session.userId !== userId) || !Object.keys(options).length) return
    try {
      sessionStore.set({ ...session, customOptions: { ...session.customOptions, ...options } })
    } catch {
      toast.warning('Браузер не смог запомнить свои варианты.')
    }
  }
  function toggle(tag: string, negative = false) {
    const list = negative ? disliked : favorite
    if (!list.includes(tag) && list.length >= 50) {
      toast.error('Можно выбрать не больше 50 тегов в каждом списке.')
      return
    }
    if (negative) {
      setDisliked((current) =>
        current.includes(tag) ? current.filter((t) => t !== tag) : [...current, tag],
      )
      setFavorite((current) => current.filter((t) => t !== tag))
    } else {
      setFavorite((current) =>
        current.includes(tag) ? current.filter((t) => t !== tag) : [...current, tag],
      )
      setDisliked((current) => current.filter((t) => t !== tag))
    }
  }
  function addCustom() {
    const value = custom.trim().toLowerCase()
    const tag = known.find((item) => tagLabel(item).toLowerCase() === value) ?? value
    if (!tag || !customGroup || favorite.includes(tag)) {
      setCustom('')
      return { favoriteGenres: favorite, options: customOptions }
    }
    if (tag.length > 100 || favorite.length >= 50) {
      toast.error('До 50 тегов, каждый длиной до 100 символов.')
      return
    }
    let options = customOptions
    if (!known.includes(tag) && !Object.hasOwn(customOptions, tag)) {
      options = { ...customOptions, [tag]: customGroup }
      setCustomOptions(options)
      rememberOptions({ [tag]: customGroup }, profile?.userId)
    }
    toggle(tag)
    setCustom('')
    return { favoriteGenres: [...favorite, tag], options }
  }
  return (
    <form
      className="preferences"
      onSubmit={(e) => {
        e.preventDefault()
        if (save.isPending) return
        const submission = addCustom()
        if (submission) save.mutate(submission)
      }}
    >
      <div className="preference-grid">
        {groups.map((group) => (
          <section className="panel preference-group" key={group.id}>
            <span className="eyebrow">{group.caption}</span>
            <h3>{group.title}</h3>
            <div className="chips">
              {[
                ...group.tags,
                ...Object.keys(customOptions).filter((tag) => customOptions[tag] === group.id),
              ].map((tag) => (
                <button
                  type="button"
                  className={cn(
                    'chip',
                    favorite.includes(tag) && 'selected',
                    !known.includes(tag) && 'custom-preference-tag',
                  )}
                  aria-pressed={favorite.includes(tag)}
                  key={tag}
                  onClick={() => toggle(tag)}
                >
                  {favorite.includes(tag) && <Check size={13} />}
                  {tagLabel(tag)}
                </button>
              ))}
              <button
                type="button"
                className="chip"
                aria-expanded={customGroup === group.id}
                onClick={() => {
                  setCustom('')
                  setCustomGroup(customGroup === group.id ? undefined : group.id)
                }}
              >
                <Plus size={13} /> Другое
              </button>
            </div>
            {customGroup === group.id && (
              <div className="input-row custom-preference-input">
                <input
                  aria-label={`Свой вариант — ${group.title}`}
                  placeholder="Введи свой вариант"
                  value={custom}
                  maxLength={100}
                  autoFocus
                  onChange={(e) => setCustom(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                      e.preventDefault()
                      addCustom()
                    }
                  }}
                />
                <Button
                  type="button"
                  variant="secondary"
                  onClick={addCustom}
                  disabled={!custom.trim()}
                >
                  Добавить
                </Button>
              </div>
            )}
          </section>
        ))}
      </div>
      <section className="panel preference-group">
        <span className="eyebrow">05 / БЕЗ ЭТОГО</span>
        <h3>Что лучше не предлагать?</h3>
        <div className="chips">
          {Array.from(new Set([...known, ...disliked])).map((tag) => (
            <button
              type="button"
              className={`chip ${disliked.includes(tag) ? 'negative' : ''}`}
              aria-pressed={disliked.includes(tag)}
              key={tag}
              onClick={() => toggle(tag, true)}
            >
              {tagLabel(tag)}
            </button>
          ))}
        </div>
      </section>
      <section className="panel preference-group">
        <h3>В каких категориях искать?</h3>
        <div className="chips">
          {(Object.keys(categories) as Category[]).map((category) => (
            <button
              type="button"
              className={`chip ${selectedCategories.includes(category) ? 'selected' : ''}`}
              aria-pressed={selectedCategories.includes(category)}
              key={category}
              onClick={() =>
                setCategories((current) =>
                  current.includes(category)
                    ? current.filter((c) => c !== category)
                    : [...current, category],
                )
              }
            >
              {categories[category]}
            </button>
          ))}
        </div>
      </section>
      {save.isError && <ErrorState error={save.error} />}
      <div className="preference-actions">
        <p className="muted">Можно изменить в любой момент в профиле.</p>
        <Button disabled={save.isPending}>
          <Save size={16} />
          {save.isPending
            ? 'Сохраняем…'
            : onboarding
              ? 'Всё готово, начнём'
              : 'Сохранить настройки'}
        </Button>
      </div>
    </form>
  )
}
