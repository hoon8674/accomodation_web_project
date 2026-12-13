<script setup>
import { RouterLink } from 'vue-router'
import { useRooms } from '../composables/useRooms'

const { rooms, loading, error } = useRooms()

function formatPrice(price) {
  return new Intl.NumberFormat('ko-KR').format(price)
}
</script>

<template>
  <section class="page-intro">
    <p class="section-kicker">객실 안내</p>
    <h1>바다와 함께 머무는<br />우리의 객실</h1>
    <p>각 객실의 분위기와 정보를 확인해 보세요.<br />객실 설명과 요금은 모두 임시 정보입니다.</p>
  </section>

  <section class="rooms-page section-pad">
    <p v-if="error" class="inline-error" role="alert">{{ error }}</p>
    <div v-else-if="loading" class="room-loading" aria-live="polite">객실 정보를 불러오고 있어요.</div>
    <div v-else class="room-grid">
      <article v-for="(room, index) in rooms" :key="room.id" class="room-card">
        <RouterLink class="room-image" :class="`room-image-${index + 1}`" :to="`/rooms/${room.id}`" :aria-label="`${room.name} 자세히 보기`">
          <img class="room-art" :src="room.image" :alt="`${room.name} 임시 이미지`" />
          <span class="room-image-tag">임시 이미지</span>
          <span class="room-image-number">0{{ index + 1 }}</span>
        </RouterLink>
        <div class="room-card-body">
          <div class="room-title-row">
            <div>
              <span class="room-type">{{ room.type }}</span>
              <h2>{{ room.name }}</h2>
            </div>
            <RouterLink class="room-arrow" :to="`/rooms/${room.id}`" :aria-label="`${room.name} 자세히 보기`">↗</RouterLink>
          </div>
          <p class="room-description">{{ room.description }}</p>
          <div class="room-meta">
            <span>최대 {{ room.capacity }}인</span>
            <span>·</span>
            <span>1박 {{ formatPrice(room.nightly_rate) }}원부터</span>
          </div>
          <RouterLink class="text-link room-detail-link" :to="`/rooms/${room.id}`">객실 자세히 보기 <span>→</span></RouterLink>
        </div>
      </article>
    </div>
    <p class="rooms-footnote">실제 객실 사진과 내용은 추후 직접 교체해 주세요.</p>
  </section>
</template>
