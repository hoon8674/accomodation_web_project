<script setup>
import { computed, onActivated, ref } from 'vue'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import AvailabilityCalendar from '../components/AvailabilityCalendar.vue'

const props = defineProps({
  section: { type: String, required: true },
})

const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const login = ref({ username: '', password: '' })
const viewState = ref('checking')
const message = ref('')
const loggingIn = ref(false)
const saving = ref(false)
const month = ref(monthStart(new Date()))
const selectedDate = ref(toDateInputValue(new Date()))
const today = toDateInputValue(new Date())
const selectedTargetId = ref('')
const periodStart = ref('')
const periodEnd = ref('')
const calendarData = ref({ rooms: [], reservations: [], room_blocks: [], seasonal_rates: [] })
const roomGroups = ref([])
const season = ref('peak')
const pricingMode = ref('custom')
const weekdayRate = ref('')
const weekendRate = ref('')
const blockReason = ref('')

const isPricing = computed(() => props.section === 'pricing')
const title = computed(() => (isPricing.value ? '객실별 기간 요금' : '객실 예약 차단'))
const monthLabel = computed(() => new Intl.DateTimeFormat('ko-KR', {
  year: 'numeric',
  month: 'long',
}).format(month.value))
const targets = computed(() => [
  ...calendarData.value.rooms.map((room) => ({
    id: `room:${room.id}`,
    name: room.name,
    roomIds: [room.id],
    type: 'room',
  })),
  ...roomGroups.value.map((group) => ({
    id: `group:${group.id}`,
    name: group.name,
    roomIds: group.room_ids,
    type: 'group',
  })),
])
const selectedTarget = computed(() => targets.value.find((target) => target.id === selectedTargetId.value))
const selectedRoomId = computed(() => (
  selectedTarget.value?.type === 'room' ? selectedTarget.value.roomIds[0] : ''
))

onActivated(loadCalendar)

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

function seasonLabel(value) {
  return { peak: '성수기', shoulder: '준성수기', off: '비수기', custom: '직접 지정' }[value] || ''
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
  return readResponse(await fetch(`${apiBase}${path}`, requestOptions(options)))
}

async function loadCalendar() {
  const alreadyAuthenticated = viewState.value === 'authenticated'
  if (!alreadyAuthenticated) viewState.value = 'checking'
  message.value = ''
  const start = toDateInputValue(new Date(month.value.getFullYear(), month.value.getMonth(), 1))
  const end = toDateInputValue(new Date(month.value.getFullYear(), month.value.getMonth() + 1, 0))
  try {
    const query = new URLSearchParams({ start_date: start, end_date: end })
    calendarData.value = await api(`/api/admin/calendar?${query}`)
    roomGroups.value = await api('/api/admin/room-groups')
    if (!targets.value.some((target) => target.id === selectedTargetId.value) && targets.value.length) {
      selectedTargetId.value = targets.value[0].id
    }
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
    await loadCalendar()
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
  loadCalendar()
}

function selectDate(date) {
  selectedDate.value = date
  const selected = new Date(`${date}T00:00:00`)
  if (
    selected.getFullYear() !== month.value.getFullYear()
    || selected.getMonth() !== month.value.getMonth()
  ) {
    month.value = monthStart(selected)
    loadCalendar()
  }
  if (!periodStart.value || periodEnd.value) {
    periodStart.value = date
    periodEnd.value = ''
  } else if (date < periodStart.value) {
    periodStart.value = date
  } else {
    periodEnd.value = date
  }
}

function selectRoomDate(room, date) {
  selectedTargetId.value = `room:${room.id}`
  selectDate(date)
}

function reservationFor(room, date) {
  return calendarData.value.reservations.find((reservation) => (
    reservation.room_id === room.id
    && reservation.check_in <= date
    && date < reservation.check_out
  ))
}

function blockFor(room, date) {
  return calendarData.value.room_blocks.find((block) => (
    block.room_id === room.id && block.start_date <= date && date <= block.end_date
  ))
}

function rateFor(room, date) {
  const rate = calendarData.value.seasonal_rates.find((item) => (
    item.room_id === room.id && item.start_date <= date && date <= item.end_date
  ))
  const weekend = isWeekendNight(date)
  if (rate) {
    const seasonalRate = weekend ? rate.weekend_rate : rate.weekday_rate
    return seasonalRate ?? rate.nightly_rate
  }
  return weekend
    ? (room.weekend_rate ?? room.nightly_rate)
    : (room.weekday_rate ?? room.nightly_rate)
}

function isWeekendNight(date) {
  const day = new Date(`${date}T00:00:00`).getDay()
  return day === 5 || day === 6
}

function seasonFor(room, date) {
  const rate = calendarData.value.seasonal_rates.find((item) => (
    item.room_id === room.id && item.start_date <= date && date <= item.end_date
  ))
  return seasonLabel(rate?.season)
}

function statusFor(room, date) {
  const reservation = reservationFor(room, date)
  if (reservation) return { type: 'reserved', label: reservation.guest_name }
  if (blockFor(room, date)) return { type: 'blocked', label: '차단' }
  return { type: 'available', label: '가능' }
}

async function savePeriod() {
  message.value = ''
  if (!periodStart.value || !periodEnd.value) {
    message.value = '달력에서 시작일과 종료일을 차례대로 선택해 주세요.'
    return
  }
  const roomIds = selectedTarget.value?.roomIds || []
  if (!roomIds.length) {
    message.value = '객실 또는 객실 그룹을 선택해 주세요.'
    return
  }
  saving.value = true
  try {
    if (isPricing.value) {
      const payload = {
        room_ids: roomIds,
        season: pricingMode.value === 'custom' ? 'custom' : season.value,
        start_date: periodStart.value,
        end_date: periodEnd.value,
        pricing_mode: pricingMode.value,
      }
      if (pricingMode.value === 'custom') {
        const rates = [Number(weekdayRate.value), Number(weekendRate.value)]
        if (rates.some((value) => !Number.isSafeInteger(value) || value < 0)) {
          message.value = '주중과 주말 요금은 각각 0원 이상의 정수로 입력해 주세요.'
          return
        }
        payload.weekday_rate = rates[0]
        payload.weekend_rate = rates[1]
      }
      await api('/api/admin/seasonal-rates/bulk', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      weekdayRate.value = ''
      weekendRate.value = ''
    } else {
      await api('/api/admin/room-blocks/bulk', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          room_ids: roomIds,
          start_date: periodStart.value,
          end_date: periodEnd.value,
          reason: blockReason.value,
        }),
      })
      blockReason.value = ''
    }
    periodStart.value = ''
    periodEnd.value = ''
    await loadCalendar()
  } catch (error) {
    message.value = error.message
  } finally {
    saving.value = false
  }
}

async function deletePeriod(item) {
  if (isPricing.value && item.end_date < today) {
    message.value = '이미 지난 기간의 요금은 변경하거나 삭제할 수 없습니다.'
    return
  }
  message.value = ''
  try {
    await api(
      isPricing.value
        ? `/api/admin/seasonal-rates/${item.id}`
        : `/api/admin/room-blocks/${item.id}`,
      { method: 'DELETE' },
    )
    await loadCalendar()
  } catch (error) {
    message.value = error.message
  }
}
</script>

<template>
  <section class="admin-page admin-dashboard">
    <AdminPageHeader
      :title="title"
      description="달력에서 기간을 선택하면 객실 현황과 설정을 확인할 수 있습니다."
      :authenticated="viewState === 'authenticated'"
      :show-nav="false"
      @logout="signOut"
    />

    <p v-if="message" class="admin-message" role="alert">{{ message }}</p>

    <form v-if="viewState === 'logged-out'" class="admin-login" @submit.prevent="signIn">
      <h2>관리자 로그인</h2>
      <label>아이디<input v-model.trim="login.username" autocomplete="username" required /></label>
      <label>비밀번호<input v-model="login.password" type="password" autocomplete="current-password" required /></label>
      <button class="button-dark" type="submit" :disabled="loggingIn">
        {{ loggingIn ? '로그인 중...' : '로그인' }} <span>→</span>
      </button>
    </form>
    <div v-else-if="viewState === 'checking'" class="admin-feedback" aria-live="polite">관리자 인증을 확인하고 있습니다...</div>
    <div v-else-if="viewState === 'error'" class="admin-feedback">
      <p>객실 설정 달력을 불러오지 못했습니다.</p>
      <button class="button-dark" type="button" @click="loadCalendar">다시 시도</button>
    </div>

    <div v-else-if="viewState === 'authenticated'" class="admin-dashboard-content">
      <div class="admin-calendar-layout">
        <section class="calendar-panel">
          <div class="calendar-toolbar">
            <div>
              <p class="section-kicker">객실별 현황</p>
              <h2>{{ monthLabel }}</h2>
            </div>
            <div class="calendar-nav">
              <button class="button-outline" type="button" aria-label="이전 달" @click="changeMonth(-1)">←</button>
              <button class="button-outline" type="button" aria-label="다음 달" @click="changeMonth(1)">→</button>
            </div>
          </div>
          <div class="calendar-legend">
            <span><i class="legend-dot is-available"></i>예약 가능</span>
            <span><i class="legend-dot is-reserved"></i>예약 있음</span>
            <span><i class="legend-dot is-blocked"></i>운영 차단</span>
          </div>
          <AvailabilityCalendar
            :month="month"
            :rooms="calendarData.rooms"
            :selected-date="selectedDate"
            :min-date="isPricing ? today : ''"
            :selected-room-id="selectedRoomId"
            :check-in="periodStart"
            :check-out="periodEnd"
            check-in-label="시작일 선택 완료"
            check-out-label="종료일 선택 완료"
            :status-for="statusFor"
            :rate-for="rateFor"
            :season-for="seasonFor"
            @select-date="selectDate"
            @select-room-date="selectRoomDate"
          />
          <p class="calendar-hint">시작일을 선택한 다음 종료일을 선택하세요. 객실 칸을 누르면 해당 객실을 선택합니다.</p>
        </section>

        <aside class="calendar-detail-panel">
          <p class="section-kicker">기간 설정</p>
          <h2>{{ selectedTarget?.name || '객실을 선택해 주세요' }}</h2>
          <label class="settings-room-select">
            적용 대상 · 객실 그룹은 선택한 객실 전체에 적용됩니다
            <select v-model="selectedTargetId">
              <option v-for="room in calendarData.rooms" :key="room.id" :value="`room:${room.id}`">객실 · {{ room.name }}</option>
              <option v-for="group in roomGroups" :key="group.id" :value="`group:${group.id}`">그룹 · {{ group.name }} ({{ group.room_ids.length }}개 객실)</option>
            </select>
          </label>
          <div class="period-date-summary">
            <div><span>시작일</span><strong>{{ periodStart ? formatDate(periodStart) : '달력에서 선택' }}</strong></div>
            <div><span>종료일</span><strong>{{ periodEnd ? formatDate(periodEnd) : '달력에서 선택' }}</strong></div>
          </div>
          <form class="management-form settings-period-form" @submit.prevent="savePeriod">
            <label v-if="isPricing && pricingMode === 'registered'">시즌
              <select v-model="season">
                <option value="peak">성수기</option>
                <option value="shoulder">준성수기</option>
                <option value="off">비수기</option>
              </select>
            </label>
            <label v-if="isPricing">요금 지정 방식
              <select v-model="pricingMode">
                <option value="custom">이 기간에 직접 입력</option>
                <option value="registered">등록된 시즌 요금으로 적용</option>
              </select>
            </label>
            <label v-if="isPricing && pricingMode === 'custom'">주중 1박 요금
              <input v-model.number="weekdayRate" type="number" min="0" step="1000" required />
            </label>
            <label v-if="isPricing && pricingMode === 'custom'">주말 1박 요금
              <input v-model.number="weekendRate" type="number" min="0" step="1000" required />
            </label>
            <label v-if="!isPricing" class="settings-reason-field">차단 메모
              <input v-model.trim="blockReason" maxlength="200" placeholder="예: 시설 점검" />
            </label>
            <button class="button-dark" type="submit" :disabled="saving">
              {{ saving ? '저장 중...' : isPricing ? '기간 요금 등록' : '예약 차단 등록' }}
            </button>
          </form>
          <p v-if="isPricing" class="settings-description">직접 입력을 선택하면 성수기·비수기 구분 없이 이 기간에 적용할 주중·주말 가격을 입력합니다. 등록 요금 사용을 선택하면 시즌을 골라 객실별로 저장한 주중·주말 가격을 적용합니다. 금요일·토요일 밤은 주말 요금이며, 동일 객실의 기간은 겹칠 수 없습니다.</p>
          <p v-else class="settings-description">차단 기간에는 새 예약을 신청할 수 없습니다. 신청 중이거나 확정된 예약이 있는 기간은 차단할 수 없습니다.</p>
        </aside>
      </div>

      <section class="calendar-detail-panel settings-period-list">
        <div class="calendar-toolbar">
          <div>
            <p class="section-kicker">현재 등록</p>
            <h2>{{ isPricing ? '기간 요금 목록' : '예약 차단 목록' }}</h2>
          </div>
        </div>
        <ul v-if="isPricing && calendarData.seasonal_rates.length" class="management-list">
          <li v-for="item in calendarData.seasonal_rates" :key="item.id">
            <span>
              <strong>{{ item.room_name }} · {{ seasonLabel(item.season) }}</strong>
              <small>{{ formatDate(item.start_date) }} – {{ formatDate(item.end_date) }} · 주중 {{ formatPrice(item.weekday_rate ?? item.nightly_rate) }}원 / 주말 {{ formatPrice(item.weekend_rate ?? item.nightly_rate) }}원</small>
              <small v-if="item.end_date < today" class="expired-rate-note">지난 기간은 변경할 수 없습니다.</small>
            </span>
            <button
              class="button-outline"
              type="button"
              :disabled="item.end_date < today"
              :title="item.end_date < today ? '지난 기간의 요금은 변경할 수 없습니다.' : ''"
              @click="deletePeriod(item)"
            >{{ item.end_date < today ? '변경 불가' : '삭제' }}</button>
          </li>
        </ul>
        <ul v-else-if="!isPricing && calendarData.room_blocks.length" class="management-list">
          <li v-for="item in calendarData.room_blocks" :key="item.id">
            <span><strong>{{ item.room_name }}</strong><small>{{ formatDate(item.start_date) }} – {{ formatDate(item.end_date) }}<template v-if="item.reason"> · {{ item.reason }}</template></small></span>
            <button class="button-outline" type="button" @click="deletePeriod(item)">해제</button>
          </li>
        </ul>
        <p v-else class="management-empty">
          {{ isPricing ? '등록된 기간 요금이 없습니다. 기본 객실 요금이 적용됩니다.' : '등록된 예약 차단이 없습니다.' }}
        </p>
      </section>
    </div>
  </section>
</template>
