<script setup>
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useRooms } from '../composables/useRooms'
import { roomDetails } from '../data/rooms'

const route = useRoute()
const { rooms, loading, error } = useRooms()
const room = computed(() => rooms.value.find((item) => item.id === route.params.id))
const details = computed(() => roomDetails[route.params.id])

function formatPrice(price) {
  return new Intl.NumberFormat('ko-KR').format(price)
}
</script>

<template>
  <section class="detail-page section-pad">
    <p v-if="loading" class="room-loading" aria-live="polite">객실 정보를 불러오고 있어요.</p>
    <p v-else-if="error" class="inline-error" role="alert">{{ error }}</p>
    <div v-else-if="!room" class="empty-state">
      <p class="section-kicker">객실 정보를 찾을 수 없습니다</p>
      <h1>다른 객실을 확인해 주세요.</h1>
      <RouterLink class="button-dark" to="/rooms">객실 목록 보기 <span>→</span></RouterLink>
    </div>
    <template v-else>
      <RouterLink class="back-link" to="/rooms">← 객실 목록</RouterLink>
      <div class="detail-heading">
        <div>
          <p class="section-kicker">{{ room.type }}</p>
          <h1>{{ room.name }}</h1>
          <p>{{ room.description }}</p>
        </div>
        <RouterLink class="button-dark" :to="{ path: '/booking', query: { room: room.id } }">
          예약 가능 날짜 보기 <span>↗</span>
        </RouterLink>
      </div>
      <div class="detail-gallery">
        <img :src="room.image" :alt="`${room.name} 임시 객실 이미지`" />
        <div class="detail-gallery-note">교체 가능한 임시 이미지</div>
      </div>
      <div class="detail-columns">
        <section class="detail-description">
          <p class="section-kicker">객실 소개</p>
          <h2>바다 가까이에서<br />편안한 하루를 보내세요</h2>
          <p>{{ details?.guide }}</p>
          <p>객실 설명과 편의시설은 실제 숙소 정보로 바꿔주세요.</p>
        </section>
        <section class="detail-facts">
          <div class="guide-row">
            <span>기준 인원</span>
            <strong>최대 {{ room.capacity }}명</strong>
          </div>
          <div class="guide-row">
            <span>요금</span>
            <strong>1박 {{ formatPrice(room.nightly_rate) }}원 (임시)</strong>
          </div>
          <div class="guide-row">
            <span>시설</span>
            <strong>침대, 욕실, 냉난방 (임시)</strong>
          </div>
          <div class="amenity-list">
            <span v-for="highlight in details?.highlights" :key="highlight">{{ highlight }}</span>
          </div>
        </section>
      </div>
      <div class="detail-booking-link">
        <span>원하는 날짜에 머무를 수 있는지 확인해 보세요.</span>
        <RouterLink class="button-dark" :to="{ path: '/booking', query: { room: room.id } }">예약 일정 확인 <span>→</span></RouterLink>
      </div>
    </template>
  </section>
</template>
