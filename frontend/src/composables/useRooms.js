import { onMounted, ref } from 'vue'
import { roomImages } from '../data/rooms'

const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export function useRooms() {
  // ref로 만든 값은 화면과 연결되어 있어 바뀌면 Vue가 필요한 부분을 다시 그립니다.
  const rooms = ref([])
  const loading = ref(true)
  const error = ref('')

  async function loadRooms() {
    loading.value = true
    error.value = ''

    try {
      // 백엔드 객실 데이터에 이 브라우저 프로젝트의 임시 이미지 경로를 붙입니다.
      const response = await fetch(`${apiBase}/api/rooms`)
      if (!response.ok) throw new Error('객실 정보를 불러오지 못했습니다.')
      rooms.value = (await response.json()).map((room) => ({
        ...room,
        image: roomImages[room.id],
      }))
    } catch (loadError) {
      error.value = `${loadError.message} 백엔드 서버가 실행 중인지 확인해 주세요.`
    } finally {
      loading.value = false
    }
  }

  onMounted(loadRooms)

  // 이 함수를 사용하는 페이지는 객실, 로딩 상태, 오류 상태를 함께 받습니다.
  return { rooms, loading, error }
}
