<script setup>
import { computed } from 'vue'

const props = defineProps({
  month: { type: Date, required: true },
  rooms: { type: Array, default: () => [] },
  selectedDate: { type: String, default: '' },
  checkIn: { type: String, default: '' },
  checkOut: { type: String, default: '' },
  checkInLabel: { type: String, default: '시작일 선택 완료' },
  checkOutLabel: { type: String, default: '종료일 선택 완료' },
  selectedRoomId: { type: String, default: '' },
  minDate: { type: String, default: '' },
  statusFor: {
    type: Function,
    default: () => ({ type: 'available', label: '가능' }),
  },
  rateFor: { type: Function, default: () => 0 },
  seasonFor: { type: Function, default: () => '' },
})

const emit = defineEmits(['select-date', 'select-room-date'])
const weekdays = ['일', '월', '화', '수', '목', '금', '토']
const dates = computed(() => {
  const first = new Date(props.month.getFullYear(), props.month.getMonth(), 1)
  first.setDate(first.getDate() - first.getDay())
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(first)
    date.setDate(first.getDate() + index)
    return dateInputValue(date)
  })
})

function dateInputValue(date) {
  const localDate = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return localDate.toISOString().slice(0, 10)
}

function isOutsideMonth(date) {
  return date.slice(0, 7) !== `${props.month.getFullYear()}-${String(props.month.getMonth() + 1).padStart(2, '0')}`
}

function formatPrice(value) {
  return new Intl.NumberFormat('ko-KR').format(value)
}

function shortRoomName(name) {
  return name.replace(/\s+/g, '')
}

function selectedRangeClass(date) {
  return {
    'is-range-date': Boolean(props.checkIn && props.checkOut && date >= props.checkIn && date < props.checkOut),
    'is-check-in': date === props.checkIn,
    'is-check-out': date === props.checkOut,
    'is-selected-date': date === props.selectedDate,
  }
}
</script>

<template>
  <div class="calendar-scroll">
    <div class="admin-month-calendar" role="grid" aria-label="객실별 날짜 현황">
      <div
        v-for="(weekday, index) in weekdays"
        :key="weekday"
        class="calendar-weekday"
        :class="{ 'is-sunday': index === 0, 'is-saturday': index === 6 }"
        role="columnheader"
      >{{ weekday }}</div>
      <div
        v-for="date in dates"
        :key="date"
        class="calendar-day"
        :class="[
          selectedRangeClass(date),
          {
            'is-outside-month': isOutsideMonth(date),
            'is-past-date': minDate && date < minDate,
          },
        ]"
        role="gridcell"
        :aria-selected="date === selectedDate"
      >
        <button
          class="calendar-date-button"
          type="button"
          :disabled="Boolean(minDate && date < minDate)"
          @click="emit('select-date', date)"
        >
          <span>{{ Number(date.slice(-2)) }}</span>
          <small v-if="date === checkIn">{{ checkInLabel }}</small>
          <small v-else-if="date === checkOut">{{ checkOutLabel }}</small>
        </button>
        <div class="calendar-day-rooms">
          <button
            v-for="room in rooms"
            :key="room.id"
            class="calendar-day-room"
            :class="[
              `cell-${statusFor(room, date).type}`,
              { 'is-focused-room': room.id === selectedRoomId && date === selectedDate },
            ]"
            type="button"
            :disabled="Boolean(minDate && date < minDate)"
            :aria-label="`${room.name}, ${date}, ${statusFor(room, date).label}, ${formatPrice(rateFor(room, date))}원`"
            @click="emit('select-room-date', room, date)"
          >
            <span class="calendar-day-room-label">{{ shortRoomName(room.name) }}</span>
            <span class="calendar-day-room-status">{{ statusFor(room, date).label }}</span>
            <small>
              {{ formatPrice(rateFor(room, date)) }}원
              <template v-if="seasonFor(room, date)"> · {{ seasonFor(room, date) }}</template>
            </small>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
