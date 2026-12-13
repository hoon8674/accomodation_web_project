<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AvailabilityCalendar from '../components/AvailabilityCalendar.vue'

const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const route = useRoute()
const router = useRouter()
// 날짜 입력의 min 값과 화면 초기값에 같은 오늘 날짜를 사용합니다.
const today = toDateInputValue(new Date())
const tomorrow = addDays(today, 1)
const dayAfter = addDays(tomorrow, 1)

const booking = ref({
  checkIn: tomorrow,
  checkOut: dayAfter,
  guests: 2,
})
const calendarMonth = ref(monthStart(new Date(`${tomorrow}T00:00:00`)))
const calendarData = ref({ rooms: [], reservations: [], room_blocks: [], seasonal_rates: [] })
const calendarLoading = ref(false)
const preferredRoomId = ref('')
const availableRooms = ref([])
const searching = ref(false)
const submitting = ref(false)
const searchMessage = ref('')
const bookingMessage = ref('')
const bookingError = ref(false)
const selectedRoom = ref(null)
const guestName = ref('')
const phone = ref('')
const request = ref('')
const customer = ref({ authenticated: false, id: '', name: '' })
const authProviders = ref([
  { id: 'kakao', name: '카카오', configured: false },
  { id: 'naver', name: '네이버', configured: false },
  { id: 'google', name: 'Google', configured: false },
])
const linkedAccounts = ref([])
const authLoading = ref(true)
const authMessage = ref('')
const authProviderLoadError = ref('')
const pendingDraftRoomId = ref('')
const showAccountLinkOptions = ref(false)

const nightCount = computed(() => {
  if (!booking.value.checkIn || !booking.value.checkOut) return 0
  const start = new Date(`${booking.value.checkIn}T00:00:00`)
  const end = new Date(`${booking.value.checkOut}T00:00:00`)
  return Math.max(0, Math.round((end - start) / 86_400_000))
})
const formattedStay = computed(() => {
  if (!booking.value.checkIn || !booking.value.checkOut) return ''
  return `${booking.value.checkIn.replaceAll('-', '.')} — ${booking.value.checkOut.replaceAll('-', '.')}`
})
const monthLabel = computed(() => new Intl.DateTimeFormat('ko-KR', {
  year: 'numeric',
  month: 'long',
}).format(calendarMonth.value))
const displayedRooms = computed(() => calendarData.value.rooms.map((room) => {
  const available = availableRooms.value.find((item) => item.id === room.id)
  const nights = booking.value.checkOut
    ? stayDates(booking.value.checkIn, booking.value.checkOut)
    : [booking.value.checkIn || tomorrow]
  const estimatedPrice = nights.reduce(
    (total, date) => total + calendarRateFor(room, date),
    0,
  )
  const blockedNight = nights
    .map((date) => calendarStatusFor(room, date))
    .find((status) => status.type !== 'available')
  const overCapacity = booking.value.guests > room.capacity
  return {
    ...room,
    available: booking.value.checkOut ? Boolean(available) : !blockedNight && !overCapacity,
    totalPrice: available?.total_price ?? estimatedPrice,
    statusLabel: booking.value.checkOut
      ? available
        ? '예약 가능'
        : blockedNight?.label || (overCapacity ? '최대 인원 초과' : '일정 확인 필요')
      : blockedNight?.label || (overCapacity ? '최대 인원 초과' : '예약 가능'),
  }
}))

watch(
  () => booking.value.checkIn,
  (checkIn) => {
    if (booking.value.checkOut && booking.value.checkOut <= checkIn) {
      booking.value.checkOut = addDays(checkIn, 1)
    }
    availableRooms.value = []
    searchMessage.value = booking.value.checkOut
      ? ''
      : '체크아웃 날짜를 선택해 주세요.'
    selectedRoom.value = null
    bookingMessage.value = ''
    bookingError.value = false
  },
)

watch(
  () => booking.value.guests,
  () => {
    if (booking.value.checkIn && booking.value.checkOut) searchAvailability()
  },
)

onMounted(async () => {
  // 객실 상세에서 넘어온 객실 ID와 날짜가 있으면 예약 화면의 초기값으로 사용합니다.
  const roomId = route.query.room
  if (typeof roomId === 'string') preferredRoomId.value = roomId

  const checkIn = route.query.check_in
  const checkOut = route.query.check_out
  if (typeof checkIn === 'string' && checkIn >= today) {
    booking.value.checkIn = checkIn
    if (typeof checkOut === 'string' && checkOut > checkIn) {
      booking.value.checkOut = checkOut
    } else {
      booking.value.checkOut = addDays(checkIn, 1)
    }
    calendarMonth.value = monthStart(new Date(`${checkIn}T00:00:00`))
  }
  if (route.query.auth === 'success') authMessage.value = '소셜 로그인이 완료되었습니다.'
  if (route.query.auth === 'linked') authMessage.value = '소셜 계정을 현재 계정에 연결했습니다. 연결된 계정으로 로그인해도 같은 예약을 확인할 수 있습니다.'
  if (route.query.auth_error) {
    const authErrors = {
      cancelled: '로그인이 취소되었습니다.',
      already_linked: '이 소셜 계정은 다른 계정에 이미 연결되어 있습니다. 계정은 자동으로 합치지 않았습니다.',
      link_session: '계정 연결 중 로그인 상태가 만료되었습니다. 다시 로그인한 뒤 연결해 주세요.',
    }
    authMessage.value = authErrors[route.query.auth_error] || '로그인에 실패했습니다. 설정 또는 제공자 상태를 확인한 뒤 다시 시도해 주세요.'
  }
  await Promise.all([loadCustomerAuth(), loadAuthProviders()])
  if (route.query.auth || route.query.auth_error) {
    const query = { ...route.query }
    delete query.auth
    delete query.auth_error
    await router.replace({ name: 'booking', query })
  }
  if (customer.value.authenticated) restoreBookingDraft()
  await loadCalendar()
  if (booking.value.checkIn && booking.value.checkOut) await searchAvailability()
  if (customer.value.authenticated && pendingDraftRoomId.value) {
    const room = availableRooms.value.find((item) => item.id === pendingDraftRoomId.value)
    if (room) selectedRoom.value = room
    else authMessage.value = '로그인 전 선택한 객실은 현재 예약할 수 없습니다. 날짜를 다시 확인해 주세요.'
  }
})

function toDateInputValue(date) {
  const localDate = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return localDate.toISOString().slice(0, 10)
}

function addDays(dateString, days) {
  const date = new Date(`${dateString}T00:00:00`)
  date.setDate(date.getDate() + days)
  return toDateInputValue(date)
}

function stayDates(start, end) {
  if (!start || !end) return []
  const dates = []
  for (let current = start; current < end; current = addDays(current, 1)) {
    dates.push(current)
  }
  return dates
}

function monthStart(value) {
  return new Date(value.getFullYear(), value.getMonth(), 1)
}

function visibleCalendarDates() {
  const first = new Date(calendarMonth.value.getFullYear(), calendarMonth.value.getMonth(), 1)
  first.setDate(first.getDate() - first.getDay())
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(first)
    date.setDate(first.getDate() + index)
    return toDateInputValue(date)
  })
}

function formatPrice(price) {
  return new Intl.NumberFormat('ko-KR').format(price)
}

function formatDate(value) {
  return value.replaceAll('-', '.')
}

function seasonLabel(season) {
  return { peak: '성수기', shoulder: '준성수기', off: '비수기', custom: '직접 지정' }[season] || ''
}

function calendarStatusFor(room, date) {
  if (date < today) return { type: 'blocked', label: '지난 날짜' }
  if (booking.value.guests > room.capacity) {
    return { type: 'blocked', label: '인원 초과' }
  }
  const reservation = calendarData.value.reservations.find((item) => (
    item.room_id === room.id && item.check_in <= date && date < item.check_out
  ))
  if (reservation) return { type: 'blocked', label: '예약 불가' }
  const block = calendarData.value.room_blocks.find((item) => (
    item.room_id === room.id && item.start_date <= date && date <= item.end_date
  ))
  if (block) return { type: 'blocked', label: '예약 불가' }
  return { type: 'available', label: '가능' }
}

function calendarRateFor(room, date) {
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

function calendarSeasonFor(room, date) {
  const rate = calendarData.value.seasonal_rates.find((item) => (
    item.room_id === room.id && item.start_date <= date && date <= item.end_date
  ))
  return seasonLabel(rate?.season)
}

async function loadCalendar() {
  calendarLoading.value = true
  try {
    const dates = visibleCalendarDates()
    const params = new URLSearchParams({
      start_date: dates[0],
      end_date: dates[dates.length - 1],
    })
    const response = await fetch(`${apiBase}/api/calendar?${params}`)
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || '예약 달력을 불러오지 못했습니다.')
    calendarData.value = result
  } catch (error) {
    searchMessage.value = error.message
  } finally {
    calendarLoading.value = false
  }
}

function changeCalendarMonth(amount) {
  calendarMonth.value = new Date(
    calendarMonth.value.getFullYear(),
    calendarMonth.value.getMonth() + amount,
    1,
  )
  loadCalendar()
}

function selectCalendarDate(date) {
  if (date < today) return
  const selected = new Date(`${date}T00:00:00`)
  if (
    selected.getFullYear() !== calendarMonth.value.getFullYear()
    || selected.getMonth() !== calendarMonth.value.getMonth()
  ) {
    calendarMonth.value = monthStart(selected)
    loadCalendar()
  }
  if (!booking.value.checkIn || booking.value.checkOut) {
    booking.value.checkIn = date
    booking.value.checkOut = ''
    selectedRoom.value = null
    availableRooms.value = []
    searchMessage.value = '체크아웃 날짜를 선택하면 객실별 예약 정보와 금액을 확인할 수 있습니다.'
    return
  }
  if (date <= booking.value.checkIn) {
    booking.value.checkIn = date
    booking.value.checkOut = ''
    selectedRoom.value = null
    availableRooms.value = []
    searchMessage.value = '체크아웃 날짜를 선택해 주세요.'
    return
  }
  booking.value.checkOut = date
  selectedRoom.value = null
  searchAvailability()
}

function selectCalendarRoom(room, date) {
  preferredRoomId.value = room.id
  if (!booking.value.checkIn || booking.value.checkOut || date <= booking.value.checkIn) {
    selectCalendarDate(date)
    return
  }
  selectCalendarDate(date)
}

async function searchAvailability() {
  availableRooms.value = []
  selectedRoom.value = null
  bookingMessage.value = ''
  searchMessage.value = ''

  if (booking.value.checkIn < today) {
    searchMessage.value = '체크인 날짜는 오늘 이후로 선택해 주세요.'
    return
  }
  if (booking.value.checkOut <= booking.value.checkIn) {
    searchMessage.value = '체크아웃 날짜는 체크인 날짜보다 뒤로 선택해 주세요.'
    return
  }

  searching.value = true
  try {
    // URL 쿼리 문자열로 날짜와 인원을 API에 보내고, API가 돌려준 객실을 화면에 표시합니다.
    const params = new URLSearchParams({
      check_in: booking.value.checkIn,
      check_out: booking.value.checkOut,
      guests: String(booking.value.guests),
    })
    const response = await fetch(`${apiBase}/api/availability?${params}`)
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || '예약 가능 여부를 확인하지 못했습니다.')
    availableRooms.value = result
    searchMessage.value = availableRooms.value.length
      ? `${availableRooms.value.length}개의 객실을 예약할 수 있습니다.`
      : preferredRoomId.value
        ? '선택한 객실은 이 일정에 예약할 수 없습니다. 다른 날짜를 확인해 주세요.'
        : '선택한 일정에 예약 가능한 객실이 없습니다. 날짜를 바꿔 다시 확인해 주세요.'
  } catch (error) {
    searchMessage.value = error.message
  } finally {
    searching.value = false
  }
}

function selectRoom(room) {
  selectedRoom.value = room
  bookingMessage.value = ''
  bookingError.value = false
  guestName.value = customer.value.name
  request.value = ''
  authMessage.value = customer.value.authenticated
    ? `${room.name} 객실을 선택했습니다.`
    : `${room.name} 객실을 선택했습니다. 예약 신청을 계속하려면 먼저 소셜 로그인을 해 주세요.`
}

async function loadCustomerAuth() {
  authLoading.value = true
  try {
    const response = await fetch(`${apiBase}/api/auth/me`, { credentials: 'include' })
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || '로그인 상태를 확인하지 못했습니다.')
    customer.value = result
    if (result.authenticated) {
      guestName.value = result.name
      await loadLinkedAccounts()
    } else {
      linkedAccounts.value = []
    }
  } catch (error) {
    authMessage.value = error.message
  } finally {
    authLoading.value = false
  }
}

async function loadLinkedAccounts() {
  try {
    const response = await fetch(`${apiBase}/api/auth/accounts`, { credentials: 'include' })
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || '연결된 계정을 불러오지 못했습니다.')
    linkedAccounts.value = result
  } catch (error) {
    authMessage.value = error.message
  }
}

async function loadAuthProviders() {
  authProviderLoadError.value = ''
  try {
    const response = await fetch(`${apiBase}/api/auth/providers`)
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || '로그인 제공자 정보를 불러오지 못했습니다.')
    authProviders.value = result
  } catch (error) {
    authProviderLoadError.value = error.message
    authMessage.value = error.message
  }
}

function saveBookingDraft() {
  sessionStorage.setItem('booking-draft', JSON.stringify({
    checkIn: booking.value.checkIn,
    checkOut: booking.value.checkOut,
    guests: booking.value.guests,
    roomId: selectedRoom.value?.id || preferredRoomId.value,
    guestName: guestName.value,
    phone: phone.value,
    request: request.value,
  }))
}

function restoreBookingDraft() {
  const storedDraft = sessionStorage.getItem('booking-draft')
  if (!storedDraft) return
  try {
    const draft = JSON.parse(storedDraft)
    if (typeof draft.checkIn === 'string' && draft.checkIn >= today) {
      booking.value.checkIn = draft.checkIn
      booking.value.checkOut = typeof draft.checkOut === 'string' && draft.checkOut > draft.checkIn
        ? draft.checkOut
        : addDays(draft.checkIn, 1)
      booking.value.guests = Number(draft.guests) || 2
      calendarMonth.value = monthStart(new Date(`${draft.checkIn}T00:00:00`))
    }
    if (typeof draft.roomId === 'string') {
      preferredRoomId.value = draft.roomId
      pendingDraftRoomId.value = draft.roomId
    }
    if (typeof draft.guestName === 'string') guestName.value = draft.guestName
    if (typeof draft.phone === 'string') phone.value = draft.phone
    if (typeof draft.request === 'string') request.value = draft.request
    sessionStorage.removeItem('booking-draft')
  } catch {
    sessionStorage.removeItem('booking-draft')
    authMessage.value = '로그인 전 예약 정보 복원에 실패했습니다. 날짜와 객실을 다시 선택해 주세요.'
  }
}

function beginSocialLogin(provider) {
  const selectedProvider = authProviders.value.find((item) => item.id === provider)
  if (!selectedProvider?.configured) {
    authMessage.value = providerConfigurationMessage(provider)
    return
  }
  saveBookingDraft()
  window.location.assign(
    `${apiBase}/api/auth/${encodeURIComponent(provider)}/start?return_to=booking`,
  )
}

function beginAccountLink(provider) {
  const selectedProvider = authProviders.value.find((item) => item.id === provider)
  if (!selectedProvider?.configured) {
    authMessage.value = providerConfigurationMessage(provider)
    return
  }
  window.location.assign(
    `${apiBase}/api/auth/${encodeURIComponent(provider)}/start?return_to=booking&intent=link`,
  )
}

function providerConfigurationMessage(provider) {
  if (authProviderLoadError.value) {
    return `로그인 제공자 설정 상태를 확인하지 못했습니다. 백엔드 연결을 확인해 주세요. (${authProviderLoadError.value})`
  }
  const clientIdVariable = {
    kakao: 'KAKAO_CLIENT_ID',
    naver: 'NAVER_CLIENT_ID',
    google: 'GOOGLE_CLIENT_ID',
  }[provider]
  const clientSecretVariable = {
    kakao: 'KAKAO_CLIENT_SECRET',
    naver: 'NAVER_CLIENT_SECRET',
    google: 'GOOGLE_CLIENT_SECRET',
  }[provider]
  const providerName = authProviders.value.find((item) => item.id === provider)?.name || provider
  return `${providerName} 로그인을 아직 사용할 수 없습니다. 백엔드 환경에 ${clientIdVariable}와 ${clientSecretVariable}을 설정하고, 개발자 콘솔에 OAuth 콜백 주소를 등록해야 합니다.`
}

async function logoutCustomer() {
  authMessage.value = ''
  try {
    const response = await fetch(`${apiBase}/api/auth/logout`, {
      method: 'POST',
      credentials: 'include',
    })
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || '로그아웃하지 못했습니다.')
    customer.value = { authenticated: false, id: '', name: '' }
    selectedRoom.value = null
    authMessage.value = '로그아웃되었습니다.'
  } catch (error) {
    authMessage.value = error.message
  }
}

async function submitBooking() {
  if (!selectedRoom.value || !customer.value.authenticated || submitting.value) return
  bookingMessage.value = ''
  bookingError.value = false

  if (booking.value.checkIn < today || booking.value.checkOut <= booking.value.checkIn) {
    bookingMessage.value = '예약 날짜를 다시 확인해 주세요.'
    bookingError.value = true
    return
  }

  submitting.value = true
  try {
    // 브라우저 입력만 믿지 않고, API가 다시 검사할 수 있도록 신청 내용을 보냅니다.
    const response = await fetch(`${apiBase}/api/reservations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({
        room_id: selectedRoom.value.id,
        check_in: booking.value.checkIn,
        check_out: booking.value.checkOut,
        guests: Number(booking.value.guests),
        guest_name: guestName.value,
        phone: phone.value,
        request: request.value,
      }),
    })
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || '예약 신청을 완료하지 못했습니다.')
    bookingMessage.value = `예약 신청이 접수되었습니다. 예약 번호는 ${result.id}입니다. 확인 후 안내드릴게요.`
    availableRooms.value = availableRooms.value.filter((room) => room.id !== selectedRoom.value.id)
    selectedRoom.value = null
    loadCalendar()
  } catch (error) {
    bookingMessage.value = error.message
    bookingError.value = true
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section class="page-intro">
    <p class="section-kicker">예약 안내</p>
    <h1>머무를 날짜를<br />선택해 주세요</h1>
    <p>지난 날짜는 선택할 수 없어요.<br />예약 신청 후 운영자가 확인해 연락드립니다.</p>
  </section>

  <section class="booking-page section-pad">
    <div class="booking-calendar-layout">
      <section class="calendar-panel booking-calendar-panel">
        <div class="calendar-toolbar">
          <div>
            <p class="section-kicker">객실별 예약 현황</p>
            <h2>{{ monthLabel }}</h2>
          </div>
          <div class="calendar-nav">
            <button class="button-outline" type="button" aria-label="이전 달" @click="changeCalendarMonth(-1)">←</button>
            <button class="button-outline" type="button" aria-label="다음 달" @click="changeCalendarMonth(1)">→</button>
          </div>
        </div>
        <div class="calendar-legend">
          <span><i class="legend-dot is-available"></i>예약 가능</span>
          <span><i class="legend-dot is-blocked"></i>예약 불가</span>
        </div>
        <p v-if="calendarLoading" class="calendar-hint" aria-live="polite">달력 정보를 불러오고 있습니다...</p>
        <AvailabilityCalendar
          :month="calendarMonth"
          :rooms="calendarData.rooms"
          :selected-date="booking.checkIn"
          :check-in="booking.checkIn"
          :check-out="booking.checkOut"
          check-in-label="체크인 선택 완료"
          check-out-label="체크아웃 선택 완료"
          :selected-room-id="selectedRoom?.id || preferredRoomId"
          :min-date="today"
          :status-for="calendarStatusFor"
          :rate-for="calendarRateFor"
          :season-for="calendarSeasonFor"
          @select-date="selectCalendarDate"
          @select-room-date="selectCalendarRoom"
        />
        <p class="calendar-hint">날짜를 한 번 눌러 체크인, 다시 눌러 체크아웃을 선택하세요. 객실별 예약 상태와 요금이 달력에 표시됩니다.</p>
      </section>

      <aside class="booking-selection-panel">
        <p class="section-kicker">선택한 일정</p>
        <h2>{{ formattedStay || '날짜를 선택해 주세요' }}</h2>
        <section class="social-auth-panel" aria-live="polite">
          <template v-if="authLoading">
            <p>로그인 상태를 확인하고 있습니다...</p>
          </template>
          <template v-else-if="customer.authenticated">
            <div class="social-auth-heading">
              <p><strong>{{ customer.name }}</strong> 계정으로 로그인되어 있습니다.</p>
              <button class="button-outline compact-button" type="button" @click="logoutCustomer">로그아웃</button>
            </div>
            <div class="linked-accounts">
              <strong>연결된 로그인 계정</strong>
              <p>{{ linkedAccounts.map((account) => account.name).join(', ') || '연결된 계정을 확인할 수 없습니다.' }}</p>
              <button
                v-if="authProviders.some((provider) => !linkedAccounts.some((account) => account.id === provider.id))"
                class="button-outline compact-button linked-accounts-toggle"
                type="button"
                :aria-expanded="showAccountLinkOptions"
                @click="showAccountLinkOptions = !showAccountLinkOptions"
              >{{ showAccountLinkOptions ? '계정 연결 닫기' : '다른 로그인 계정 연결' }}</button>
              <div
                v-if="showAccountLinkOptions && authProviders.some((provider) => !linkedAccounts.some((account) => account.id === provider.id))"
                class="social-auth-buttons"
              >
                <button
                  v-for="provider in authProviders.filter((item) => !linkedAccounts.some((account) => account.id === item.id))"
                  :key="provider.id"
                  :class="[
                    'social-auth-button',
                    `social-login-${provider.id}`,
                    { 'is-unconfigured': !provider.configured },
                  ]"
                  type="button"
                  :title="provider.configured ? `${provider.name} 계정 연결` : `${provider.name} 계정 연결을 위해 OAuth 설정이 필요합니다.`"
                  @click="beginAccountLink(provider.id)"
                >{{ provider.configured ? `${provider.name} 계정 연결` : `${provider.name} 계정 연결 · 설정 필요` }}</button>
              </div>
            </div>
            <p class="social-auth-note">다른 제공자 로그인은 자동으로 같은 사람인지 판별하지 않습니다. 계정을 연결한 경우에만 같은 예약 계정으로 사용됩니다. 소셜 로그인 자체는 실명이나 휴대전화 명의 인증이 아닙니다.</p>
          </template>
          <template v-else>
            <h3>예약 전 로그인해 주세요</h3>
            <p class="social-auth-note">예약할 때 사용한 계정을 잊지 않도록 로그인 후 다른 소셜 계정도 연결해 두세요. 연결된 계정은 같은 예약 내역을 공유합니다. 예약자 이름과 연락처는 별도로 입력하며, SMS 인증은 추후 연동할 예정입니다.</p>
            <div class="social-auth-buttons">
              <button
                v-for="provider in authProviders"
                :key="provider.id"
                :class="[
                  'social-auth-button',
                  `social-login-${provider.id}`,
                  { 'is-unconfigured': !provider.configured },
                ]"
                type="button"
                :title="provider.configured ? `${provider.name} 로그인` : `${provider.name} 로그인을 위해 OAuth 설정이 필요합니다.`"
                @click="beginSocialLogin(provider.id)"
              >{{ provider.configured ? `${provider.name} 로그인` : `${provider.name} 로그인 · 설정 필요` }}</button>
            </div>
            <p v-if="authProviders.length && !authProviders.some((provider) => provider.configured)" class="social-auth-note">아직 로그인 제공자가 활성화되지 않았습니다. 버튼을 누르면 필요한 백엔드 환경 변수와 설정 방법을 안내합니다.</p>
          </template>
          <p v-if="authMessage" class="form-message" aria-live="polite">{{ authMessage }}</p>
        </section>
        <div v-if="selectedRoom && !customer.authenticated" class="booking-login-required" role="status">
          <strong>{{ selectedRoom.name }} 선택 완료</strong>
          <p>예약 신청을 이어가려면 위에서 설정이 완료된 소셜 계정으로 로그인해 주세요. 로그인 후에도 이 객실과 날짜 선택은 유지됩니다.</p>
        </div>
        <div class="booking-stay-values">
          <div :class="{ 'is-date-selected': booking.checkIn }"><span>체크인</span><strong>{{ booking.checkIn ? `${formatDate(booking.checkIn)} · 선택 완료` : '미선택' }}</strong></div>
          <div :class="{ 'is-date-selected': booking.checkOut }"><span>체크아웃</span><strong>{{ booking.checkOut ? `${formatDate(booking.checkOut)} · 선택 완료` : '날짜 선택 중' }}</strong></div>
          <div><span>숙박</span><strong>{{ nightCount ? `${nightCount}박` : '—' }}</strong></div>
        </div>
        <label class="booking-guest-picker">
          숙박 인원
          <select v-model.number="booking.guests" aria-label="숙박 인원">
            <option :value="1">1명</option>
            <option :value="2">2명</option>
            <option :value="3">3명</option>
            <option :value="4">4명</option>
          </select>
        </label>
        <p v-if="searchMessage" class="booking-calendar-message" aria-live="polite">{{ searching ? '일정별 예약 가능 여부와 요금을 확인하고 있습니다...' : searchMessage }}</p>

        <div v-if="displayedRooms.length" class="booking-room-summary">
          <h3>{{ booking.checkOut ? '선택한 기간의 객실 정보' : '선택 날짜의 객실 정보' }}</h3>
          <article
            v-for="room in displayedRooms"
            :key="room.id"
            class="booking-room-summary-card"
            :class="[
              `state-${room.available ? 'available' : 'blocked'}`,
              { 'is-preferred-room': room.id === preferredRoomId },
            ]"
          >
            <div class="booking-room-summary-heading">
              <strong>{{ room.name }}</strong>
              <span>{{ room.statusLabel }}</span>
            </div>
            <p>기준 {{ room.capacity }}인 · {{ formatPrice(room.totalPrice) }}원{{ booking.checkOut ? ` · ${nightCount}박 총액` : ' / 박' }}</p>
            <button
              v-if="room.available && booking.checkOut"
              class="button-dark compact-button"
              type="button"
              @click="selectRoom(availableRooms.find((item) => item.id === room.id))"
            >이 객실 선택</button>
          </article>
        </div>

        <p
          v-if="bookingMessage && !selectedRoom"
          class="form-message booking-result-message"
          :class="{ 'is-error': bookingError }"
          aria-live="polite"
        >{{ bookingMessage }}</p>

        <form v-if="selectedRoom && customer.authenticated" class="booking-request-form" @submit.prevent="submitBooking">
          <div class="booking-request-heading">
            <div>
              <p class="section-kicker">예약 신청</p>
              <h2>{{ selectedRoom.name }}</h2>
            </div>
            <span>{{ formattedStay }} · {{ nightCount }}박 · {{ booking.guests }}명</span>
          </div>
          <p class="booking-estimate">예상 금액 {{ formatPrice(selectedRoom.total_price) }}원</p>
          <ul class="booking-price-breakdown">
            <li v-for="night in selectedRoom.nightly_rates" :key="night.date">
              {{ formatDate(night.date) }} · {{ formatPrice(night.nightly_rate) }}원
              <small v-if="night.season">{{ seasonLabel(night.season) }}</small>
            </li>
          </ul>
          <div class="reservation-form-fields">
            <label>
              예약자 이름
              <input v-model.trim="guestName" type="text" maxlength="60" autocomplete="name" required placeholder="이름을 입력해 주세요" />
            </label>
            <label>
              연락처
              <input v-model.trim="phone" type="tel" maxlength="30" autocomplete="tel" required placeholder="010-0000-0000" />
              <small class="phone-verification-note">전화번호는 소셜 계정과 별도로 입력받습니다. 휴대전화 인증은 SMS 발송 서비스 연동 후 제공됩니다.</small>
            </label>
            <label class="request-field">
              요청 사항 <span class="optional-label">선택</span>
              <textarea v-model.trim="request" maxlength="500" rows="3" placeholder="숙소에 전달할 내용을 적어주세요"></textarea>
            </label>
          </div>
          <p v-if="bookingMessage" class="form-message" :class="{ 'is-error': bookingError }" aria-live="polite">{{ bookingMessage }}</p>
          <button class="button-dark submit-button" type="submit" :disabled="submitting">
            {{ submitting ? '접수 중...' : '예약 신청 접수하기' }} <span>→</span>
          </button>
          <p class="form-disclaimer">예약 신청 후 운영자가 확인해 연락드립니다. 요금과 정보는 임시입니다.</p>
        </form>
      </aside>
    </div>
  </section>
</template>
