import {describe, it, expect} from 'vitest'
import {parseCsv} from '../src/pages/ReviewStats'
import {primaryEmotion, type Review} from '../src/pages/reviewData'

describe('review reports',()=>{
  it('reads quoted comments, escaped quotes, CRLF and newlines',()=>{
    expect(parseCsv('\ufefftext;id\r\n"Отлично; ""да""";1\r\n"первая\nвторая";2')).toEqual(['Отлично; "да"','первая\nвторая'])
    expect(parseCsv('id,Отзыв\n123,"хорошо, спасибо"')).toEqual(['хорошо, спасибо'])
  })
  it('rejects invalid batches',()=>{
    for(const input of ['id\n1','text\n"x','text\n'+'a\n'.repeat(21)]) expect(()=>parseCsv(input)).toThrow()
  })
  it('distinguishes conflicting text scores from vocal affect',()=>{
    const r={emotion:'happy',sentiment:'negative'} as Review
    expect(primaryEmotion(r,'text')).toBeNull()
    expect(primaryEmotion(r,'voice')).toBe('happy')
  })
})

it('handles multiple text labels while keeping acoustic results separate', async()=>{
  const {emotionLabel,labelsForReview}=await import('../src/pages/reviewData')
  const result={emotion:'neutral',textEmotions:['Сомнение','Разочарование']} as Review
  expect(emotionLabel(result,'text')).toBe('Сомнение · Разочарование')
  expect(emotionLabel(result,'voice')).toBe('Спокойствие')
  expect(labelsForReview({result,source:'voice',id:'1',createdAt:''})).toEqual(result.textEmotions)
})
