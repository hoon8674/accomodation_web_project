import oceanRoomPlaceholder from '../assets/ocean-room-placeholder.svg'
import gardenRoomPlaceholder from '../assets/garden-room-placeholder.svg'
import privateRoomPlaceholder from '../assets/private-room-placeholder.svg'

export const roomImages = {
  'ocean-room-01': oceanRoomPlaceholder,
  'garden-room-02': gardenRoomPlaceholder,
  'family-room-03': privateRoomPlaceholder,
}

export const roomDetails = {
  'ocean-room-01': {
    highlights: ['바다 전망', '개별 테라스', '침대 객실', '전용 욕실'],
    guide: '파도 소리를 가까이에서 들으며 쉬어갈 수 있는 임시 객실 안내입니다.',
  },
  'garden-room-02': {
    highlights: ['정원 전망', '야외 휴식 공간', '침대 객실', '전용 욕실'],
    guide: '초록 정원과 함께 편안한 시간을 보내는 임시 객실 안내입니다.',
  },
  'family-room-03': {
    highlights: ['독채형', '가족 여행', '거실 공간', '전용 욕실'],
    guide: '가족과 친구가 함께 머물 수 있는 임시 객실 안내입니다.',
  },
}
