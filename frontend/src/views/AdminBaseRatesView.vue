<script setup>
import { onActivated, ref } from 'vue'
import AdminPageHeader from '../components/AdminPageHeader.vue'

const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const viewState = ref('checking')
const message = ref('')
const rooms = ref([])
const rates = ref({})
const seasonRates = ref({})
const savingRoomId = ref('')
const savingSeasonKey = ref('')
const seasons = [
  { id: 'peak', label: '성수기' },
  { id: 'shoulder', label: '준성수기' },
  { id: 'off', label: '비수기' },
]

onActivated(load)

async function readResponse(response) {
  const result = await response.json()
  if (!response.ok) {
    const error = new Error(result.detail || '요청을 처리하지 못했습니다.')
    error.status = response.status
    throw error
  }
  return result
}

async function api(path, options = {}) {
  return readResponse(await fetch(`${apiBase}${path}`, {
    ...options,
    credentials: 'include',
  }))
}

async function load() {
  const alreadyAuthenticated = viewState.value === 'authenticated'
  if (!alreadyAuthenticated) viewState.value = 'checking'
  message.value = ''
  try {
    const today = new Date()
    const localToday = new Date(today.getTime() - today.getTimezoneOffset() * 60_000)
      .toISOString()
      .slice(0, 10)
    const query = new URLSearchParams({ start_date: localToday, end_date: localToday })
    const calendar = await api(`/api/admin/calendar?${query}`)
    rooms.value = calendar.rooms
    const savedSeasonRates = await api('/api/admin/season-rates')
    rates.value = Object.fromEntries(rooms.value.map((room) => [room.id, {
      weekday_rate: room.weekday_rate ?? room.nightly_rate,
      weekend_rate: room.weekend_rate ?? room.nightly_rate,
    }]))
    seasonRates.value = Object.fromEntries(rooms.value.map((room) => [room.id,
      Object.fromEntries(seasons.map(({ id }) => [id, {
        weekday_rate: '',
        weekend_rate: '',
        configured: false,
      }])),
    ]))
    savedSeasonRates.forEach((rate) => {
      seasonRates.value[rate.room_id][rate.season] = {
        weekday_rate: rate.weekday_rate,
        weekend_rate: rate.weekend_rate,
        configured: true,
      }
    })
    viewState.value = 'authenticated'
  } catch (error) {
    if (error.status === 401) {
      viewState.value = 'logged-out'
      return
    }
    if (!alreadyAuthenticated) viewState.value = 'error'
    message.value = error.message
  }
}

async function saveRate(room) {
  message.value = ''
  const roomRates = rates.value[room.id]
  if (
    !Number.isSafeInteger(roomRates?.weekday_rate) || roomRates.weekday_rate < 0
    || !Number.isSafeInteger(roomRates?.weekend_rate) || roomRates.weekend_rate < 0
  ) {
    message.value = '주중과 주말 기본 요금은 각각 0원 이상의 정수로 입력해 주세요.'
    return
  }

  savingRoomId.value = room.id
  try {
    const updatedRoom = await api(`/api/admin/rooms/${encodeURIComponent(room.id)}/base-rate`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(roomRates),
    })
    rooms.value = rooms.value.map((item) => (
      item.id === room.id ? { ...item, ...updatedRoom } : item
    ))
    rates.value[room.id] = {
      weekday_rate: updatedRoom.weekday_rate,
      weekend_rate: updatedRoom.weekend_rate,
    }
    message.value = `${room.name} 기본 요금을 저장했습니다.`
  } catch (error) {
    if (error.status === 401) viewState.value = 'logged-out'
    message.value = error.message
  } finally {
    savingRoomId.value = ''
  }
}

async function saveSeasonRate(room, season) {
  message.value = ''
  const configuredRate = seasonRates.value[room.id][season.id]
  if (
    !Number.isSafeInteger(configuredRate.weekday_rate) || configuredRate.weekday_rate < 0
    || !Number.isSafeInteger(configuredRate.weekend_rate) || configuredRate.weekend_rate < 0
  ) {
    message.value = '시즌 주중·주말 요금은 각각 0원 이상의 정수로 입력해 주세요.'
    return
  }

  const key = `${room.id}:${season.id}`
  savingSeasonKey.value = key
  try {
    const saved = await api(
      `/api/admin/rooms/${encodeURIComponent(room.id)}/season-rates/${season.id}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(configuredRate),
      },
    )
    seasonRates.value[room.id][season.id] = {
      weekday_rate: saved.weekday_rate,
      weekend_rate: saved.weekend_rate,
      configured: true,
    }
    message.value = `${room.name} ${season.label} 요금을 저장했습니다.`
  } catch (error) {
    if (error.status === 401) viewState.value = 'logged-out'
    message.value = error.message
  } finally {
    savingSeasonKey.value = ''
  }
}

async function signOut() {
  message.value = ''
  try {
    await api('/api/admin/logout', { method: 'POST' })
    rooms.value = []
    rates.value = {}
    seasonRates.value = {}
    viewState.value = 'logged-out'
  } catch (error) {
    message.value = error.message
  }
}
</script>

<template>
  <section class="admin-page admin-dashboard">
    <AdminPageHeader
      title="요금 관리"
      description="객실별 기본 요금과 기간 요금에 사용할 성수기·준성수기·비수기 요금을 설정합니다."
      :authenticated="viewState === 'authenticated'"
      :show-nav="false"
      @logout="signOut"
    />

    <p v-if="message" class="admin-message" role="status">{{ message }}</p>
    <div v-if="viewState === 'checking'" class="admin-feedback" aria-live="polite">관리자 인증을 확인하고 있습니다...</div>
    <div v-else-if="viewState === 'logged-out'" class="admin-feedback">
      요금을 관리하려면 관리자 로그인이 필요합니다.
      <RouterLink class="button-outline" to="/admin">관리자 로그인으로 이동</RouterLink>
    </div>
    <div v-else-if="viewState === 'error'" class="admin-feedback">
      <p>기본 요금을 불러오지 못했습니다.</p>
      <button class="button-dark" type="button" @click="load">다시 시도</button>
    </div>

    <section v-else class="calendar-detail-panel base-rate-panel">
      <div class="calendar-toolbar">
        <div>
          <p class="section-kicker">기본 요금 + 시즌별 저장 요금</p>
          <h2>객실 요금표</h2>
        </div>
      </div>
      <ul class="base-rate-list">
        <li v-for="room in rooms" :key="room.id">
          <div class="season-rate-list">
            <h3 class="season-rate-title">시즌별 요금 저장 · 기간 요금에서 불러올 가격</h3>
            <div v-for="season in seasons" :key="season.id" class="season-rate-row">
              <div class="season-rate-heading">
                <strong>{{ season.label }}</strong>
                <small>{{ seasonRates[room.id][season.id].configured ? '등록됨 · 기간 요금에서 불러올 수 있습니다.' : '미등록' }}</small>
              </div>
              <form class="base-rate-form" @submit.prevent="saveSeasonRate(room, season)">
                <label class="base-rate-input">
                  <span>{{ season.label }} 주중</span>
                  <input
                    v-model.number="seasonRates[room.id][season.id].weekday_rate"
                    type="number"
                    min="0"
                    step="1000"
                    required
                  />
                  <span>원 / 박</span>
                </label>
                <label class="base-rate-input">
                  <span>{{ season.label }} 주말</span>
                  <input
                    v-model.number="seasonRates[room.id][season.id].weekend_rate"
                    type="number"
                    min="0"
                    step="1000"
                    required
                  />
                  <span>원 / 박</span>
                </label>
                <button
                  class="button-dark"
                  type="submit"
                  :disabled="savingSeasonKey === `${room.id}:${season.id}`"
                >
                  {{ savingSeasonKey === `${room.id}:${season.id}` ? '저장 중...' : '시즌 요금 저장' }}
                </button>
              </form>
            </div>
          </div>
          <div class="base-rate-room-heading">
            <div class="base-rate-room">
              <strong>{{ room.name }} 기본 요금</strong>
              <span>금요일·토요일 밤은 주말 요금, 나머지는 주중 요금입니다.</span>
            </div>
            <form class="base-rate-form" @submit.prevent="saveRate(room)">
              <label class="base-rate-input">
                <span>{{ room.name }} 주중 기본</span>
                <input
                  v-model.number="rates[room.id].weekday_rate"
                  type="number"
                  min="0"
                  step="1000"
                  required
                />
                <span>원 / 박</span>
              </label>
              <label class="base-rate-input">
                <span>{{ room.name }} 주말 기본</span>
                <input
                  v-model.number="rates[room.id].weekend_rate"
                  type="number"
                  min="0"
                  step="1000"
                  required
                />
                <span>원 / 박</span>
              </label>
              <button class="button-dark" type="submit" :disabled="savingRoomId === room.id">
                {{ savingRoomId === room.id ? '저장 중...' : '기본 요금 저장' }}
              </button>
            </form>
          </div>
        </li>
      </ul>
      <p v-if="!rooms.length" class="management-empty">등록된 객실이 없습니다.</p>
      <p class="settings-description">기간 요금 화면에서 기간을 지정한 뒤, 직접 주중·주말 요금을 입력하거나 여기 등록한 시즌 요금을 불러와 적용할 수 있습니다. 이미 접수된 예약의 금액은 신청 당시 금액으로 유지됩니다.</p>
    </section>
  </section>
</template>
