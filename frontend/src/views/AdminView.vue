<script setup>
import { computed, onActivated, ref } from 'vue'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import AvailabilityCalendar from '../components/AvailabilityCalendar.vue'

const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const login = ref({ username: '', password: '' })
const viewState = ref('checking')
const message = ref('')
const calendarData = ref({ rooms: [], reservations: [], room_blocks: [], seasonal_rates: [] })
const busyId = ref('')
const loggingIn = ref(false)
const refreshing = ref(false)
const month = ref(monthStart(new Date()))
const selectedDate = ref(toDateInputValue(new Date()))
const selectedRoomId = ref('')

const calendarDates = computed(() => {
  const first = new Date(month.value.getFullYear(), month.value.getMonth(), 1)
  first.setDate(first.getDate() - first.getDay())
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(first)
    date.setDate(first.getDate() + index)
    return toDateInputValue(date)
  })
})

const selectedRooms = computed(() => calendarData.value.rooms.map((room) => {
  const reservation = calendarData.value.reservations.find((item) => (
    item.room_id === room.id && item.check_in <= selectedDate.value && selectedDate.value < item.check_out
  ))
  const block = calendarData.value.room_blocks.find((item) => (
    item.room_id === room.id && item.start_date <= selectedDate.value && selectedDate.value <= item.end_date
  ))
  const rate = calendarData.value.seasonal_rates.find((item) => (
    item.room_id === room.id && item.start_date <= selectedDate.value && selectedDate.value <= item.end_date
  ))
  return {
    ...room,
    reservation,
    block,
    nightlyRate: rateFor(room, selectedDate.value),
    season: rate?.season || '',
    status: reservation ? 'reserved' : block ? 'blocked' : 'available',
  }
}))

const focusedRoom = computed(() => selectedRooms.value.find((room) => room.id === selectedRoomId.value))
const monthLabel = computed(() => new Intl.DateTimeFormat('ko-KR', {
  year: 'numeric',
  month: 'long',
}).format(month.value))

onActivated(refreshCalendar)

function monthStart(value) {
  return new Date(value.getFullYear(), value.getMonth(), 1)
}

function toDateInputValue(value) {
  const localDate = new Date(value.getTime() - value.getTimezoneOffset() * 60_000)
  return localDate.toISOString().slice(0, 10)
}

function formatDate(value) {
  return value.replaceAll('-', '.')
}

function formatPrice(value) {
  return new Intl.NumberFormat('ko-KR').format(value)
}

function seasonLabel(season) {
  return { peak: '성수기', shoulder: '준성수기', off: '비수기', custom: '직접 지정' }[season] || ''
}

function statusLabel(status) {
  return {
    pending: '확인 대기',
    confirmed: '예약 확정',
    rejected: '예약 거절',
    cancelled: '예약 취소',
  }[status] || status
}

function requestOptions(options = {}) {
  return { ...options, credentials: 'include' }
}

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
  const response = await fetch(`${apiBase}${path}`, requestOptions(options))
  return readResponse(response)
}

async function refreshCalendar() {
  const alreadyAuthenticated = viewState.value === 'authenticated'
  if (!alreadyAuthenticated) viewState.value = 'checking'
  refreshing.value = true
  message.value = ''
  const first = calendarDates.value[0]
  const last = calendarDates.value[calendarDates.value.length - 1]
  try {
    const query = new URLSearchParams({ start_date: first, end_date: last })
    calendarData.value = await api(`/api/admin/calendar?${query}`)
    viewState.value = 'authenticated'
  } catch (error) {
    if (error.status === 401) {
      viewState.value = 'logged-out'
      return
    }
    if (!alreadyAuthenticated) viewState.value = 'error'
    message.value = error.message
  } finally {
    refreshing.value = false
  }
}

async function signIn() {
  if (loggingIn.value) return
  loggingIn.value = true
  message.value = ''
  try {
    await api('/api/admin/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(login.value),
    })
    login.value.password = ''
    await refreshCalendar()
  } catch (error) {
    message.value = error.message
  } finally {
    loggingIn.value = false
  }
}

async function signOut() {
  message.value = ''
  try {
    await api('/api/admin/logout', { method: 'POST' })
    calendarData.value = { rooms: [], reservations: [], room_blocks: [], seasonal_rates: [] }
    viewState.value = 'logged-out'
  } catch (error) {
    message.value = error.message
  }
}

function changeMonth(amount) {
  month.value = new Date(month.value.getFullYear(), month.value.getMonth() + amount, 1)
  selectedDate.value = toDateInputValue(month.value)
  selectedRoomId.value = ''
  refreshCalendar()
}

function selectDate(date) {
  selectedDate.value = date
  selectedRoomId.value = ''
  const selected = new Date(`${date}T00:00:00`)
  if (
    selected.getFullYear() !== month.value.getFullYear()
    || selected.getMonth() !== month.value.getMonth()
  ) {
    month.value = monthStart(selected)
    refreshCalendar()
  }
}

function changeSelectedDate() {
  const selected = new Date(`${selectedDate.value}T00:00:00`)
  selectedRoomId.value = ''
  if (selected.getFullYear() !== month.value.getFullYear() || selected.getMonth() !== month.value.getMonth()) {
    month.value = monthStart(selected)
    refreshCalendar()
  }
}

function selectRoomDate(room, date) {
  selectDate(date)
  selectedRoomId.value = room.id
}

function cellInfo(room, date) {
  const reservation = calendarData.value.reservations.find((item) => (
    item.room_id === room.id && item.check_in <= date && date < item.check_out
  ))
  if (reservation) return { type: 'reserved', label: reservation.guest_name }
  const block = calendarData.value.room_blocks.find((item) => (
    item.room_id === room.id && item.start_date <= date && date <= item.end_date
  ))
  if (block) return { type: 'blocked', label: '차단' }
  return { type: 'available', label: '가능' }
}

function rateFor(room, date) {
  const rate = calendarData.value.seasonal_rates.find((item) => (
    item.room_id === room.id && item.start_date <= date && date <= item.end_date
  ))
  const day = new Date(`${date}T00:00:00`).getDay()
  const weekend = day === 5 || day === 6
  if (rate) {
    const seasonalRate = weekend ? rate.weekend_rate : rate.weekday_rate
    return seasonalRate ?? rate.nightly_rate
  }
  return weekend
    ? (room.weekend_rate ?? room.nightly_rate)
    : (room.weekday_rate ?? room.nightly_rate)
}

function rateSeasonFor(room, date) {
  return calendarData.value.seasonal_rates.find((item) => (
    item.room_id === room.id && item.start_date <= date && date <= item.end_date
  ))?.season || ''
}

function reservationBreakdown(reservation) {
  try {
    return JSON.parse(reservation.price_breakdown || '[]')
  } catch (error) {
    message.value = '예약 금액 내역을 읽지 못했습니다.'
    return []
  }
}

async function updateStatus(reservation, status) {
  if (busyId.value) return
  busyId.value = reservation.id
  message.value = ''
  try {
    const updatedReservation = await api(`/api/admin/reservations/${encodeURIComponent(reservation.id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    })
    calendarData.value.reservations = calendarData.value.reservations
      .filter((item) => item.id !== reservation.id || ['pending', 'confirmed'].includes(updatedReservation.status))
      .map((item) => item.id === reservation.id
        ? { ...item, status: updatedReservation.status }
        : item)
  } catch (error) {
    if (error.status === 401) viewState.value = 'logged-out'
    message.value = error.message
  } finally {
    busyId.value = ''
  }
}

</script>

<template>
  <section class="admin-page admin-dashboard">
    <AdminPageHeader
      title="예약 현황"
      description="날짜별 객실 현황과 요금을 확인하고 관리합니다."
      :authenticated="viewState === 'authenticated'"
      :refreshing="refreshing"
      show-refresh
      :show-nav="false"
      @refresh="refreshCalendar"
      @logout="signOut"
    />

    <p v-if="message" class="admin-message" role="alert">{{ message }}</p>

    <form v-if="viewState === 'logged-out'" class="admin-login" @submit.prevent="signIn">
      <h2>관리자 로그인</h2>
      <label>
        아이디
        <input v-model.trim="login.username" autocomplete="username" required />
      </label>
      <label>
        비밀번호
        <input v-model="login.password" type="password" autocomplete="current-password" required />
      </label>
      <button class="button-dark" type="submit" :disabled="loggingIn">
        {{ loggingIn ? '로그인 중...' : '로그인' }} <span>→</span>
      </button>
    </form>
    <div v-else-if="viewState === 'checking'" class="admin-feedback" aria-live="polite">
      관리자 인증을 확인하고 있습니다...
    </div>
    <div v-else-if="viewState === 'error'" class="admin-feedback">
      <p>예약 캘린더를 불러오지 못했습니다.</p>
      <button class="button-dark" type="button" @click="refreshCalendar">다시 시도</button>
    </div>

    <div v-else-if="viewState === 'authenticated'" class="admin-dashboard-content">
      <div class="admin-calendar-layout">
      <section class="calendar-panel">
        <div class="calendar-toolbar">
          <div>
            <p class="section-kicker">객실별 예약 현황</p>
            <h2>{{ monthLabel }}</h2>
          </div>
          <div class="calendar-nav">
            <button class="button-outline" type="button" aria-label="이전 달" @click="changeMonth(-1)">←</button>
            <button class="button-outline" type="button" @click="changeMonth(1)">다음 달 →</button>
          </div>
        </div>
        <div class="calendar-legend">
          <span><i class="legend-dot is-available"></i>가능</span>
          <span><i class="legend-dot is-reserved"></i>예약</span>
          <span><i class="legend-dot is-blocked"></i>차단</span>
        </div>
        <AvailabilityCalendar
          :month="month"
          :rooms="calendarData.rooms"
          :selected-date="selectedDate"
          :selected-room-id="selectedRoomId"
          :status-for="cellInfo"
          :rate-for="rateFor"
          :season-for="(room, date) => seasonLabel(rateSeasonFor(room, date))"
          @select-date="selectDate"
          @select-room-date="selectRoomDate"
        />
      </section>

      <section class="calendar-detail-panel">
        <div class="calendar-toolbar">
          <div>
            <p class="section-kicker">선택한 날짜</p>
            <h2>{{ formatDate(selectedDate) }}</h2>
          </div>
          <label class="calendar-date-picker">
            날짜 이동
            <input v-model="selectedDate" type="date" @change="changeSelectedDate" />
          </label>
        </div>
        <div class="selected-room-list">
          <button
            v-for="room in selectedRooms"
            :key="room.id"
            class="selected-room-card"
            :class="{ 'is-focused': room.id === selectedRoomId }"
            type="button"
            @click="selectedRoomId = room.id"
          >
            <div>
              <strong>{{ room.name }}</strong>
              <span>{{ formatPrice(room.nightlyRate) }}원 / 박 <small v-if="room.season">· {{ seasonLabel(room.season) }}</small></span>
            </div>
            <span class="calendar-state" :class="`state-${room.status}`">
              {{ room.reservation ? `${statusLabel(room.reservation.status)} · ${room.reservation.guest_name}` : room.block ? '예약 차단' : '예약 가능' }}
            </span>
          </button>
          <p v-if="!selectedRooms.length" class="admin-feedback">객실 정보를 불러오는 중입니다.</p>
        </div>

        <article v-if="focusedRoom?.reservation" class="calendar-reservation-detail">
          <p class="section-kicker">예약 상세</p>
          <h3>{{ focusedRoom.reservation.room_name }} · {{ focusedRoom.reservation.guest_name }}</h3>
          <dl class="reservation-details">
            <div><dt>예약 번호</dt><dd>{{ focusedRoom.reservation.id }}</dd></div>
            <div><dt>연락처</dt><dd><a :href="`tel:${focusedRoom.reservation.phone}`">{{ focusedRoom.reservation.phone }}</a></dd></div>
            <div><dt>투숙 일정</dt><dd>{{ formatDate(focusedRoom.reservation.check_in) }} – {{ formatDate(focusedRoom.reservation.check_out) }}</dd></div>
            <div><dt>인원</dt><dd>{{ focusedRoom.reservation.guests }}명</dd></div>
            <div>
              <dt>예약 금액</dt>
              <dd>{{ focusedRoom.reservation.price_breakdown === '[]' ? '기록 없음' : `${formatPrice(focusedRoom.reservation.total_price)}원` }}</dd>
            </div>
            <div v-if="focusedRoom.reservation.request"><dt>요청 사항</dt><dd>{{ focusedRoom.reservation.request }}</dd></div>
          </dl>
          <div class="reservation-price-breakdown">
            <span v-for="night in reservationBreakdown(focusedRoom.reservation)" :key="night.date">
              {{ formatDate(night.date) }} · {{ formatPrice(night.nightly_rate) }}원
            </span>
          </div>
          <div class="reservation-actions">
            <button
              v-if="focusedRoom.reservation.status === 'pending'"
              class="button-dark"
              type="button"
              :disabled="busyId === focusedRoom.reservation.id"
              @click.stop="updateStatus(focusedRoom.reservation, 'confirmed')"
            >예약 승인</button>
            <button
              v-if="focusedRoom.reservation.status === 'pending'"
              class="button-outline"
              type="button"
              :disabled="busyId === focusedRoom.reservation.id"
              @click.stop="updateStatus(focusedRoom.reservation, 'rejected')"
            >거절</button>
            <button
              v-if="['pending', 'confirmed'].includes(focusedRoom.reservation.status)"
              class="button-outline"
              type="button"
              :disabled="busyId === focusedRoom.reservation.id"
              @click.stop="updateStatus(focusedRoom.reservation, 'cancelled')"
            >예약 취소</button>
          </div>
        </article>
        <p v-else-if="focusedRoom?.block" class="calendar-block-detail">
          이 객실은 선택한 날짜에 예약이 차단되어 있습니다. {{ focusedRoom.block.reason }}
        </p>
        <p v-else-if="focusedRoom" class="calendar-block-detail">
          선택한 날짜에는 이 객실의 예약이 없습니다.
        </p>
      </section>
      </div>
    </div>
  </section>
</template>
