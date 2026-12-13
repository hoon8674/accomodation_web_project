<script setup>
import { RouterLink } from 'vue-router'
import coastPlaceholder from '../assets/coast-placeholder.svg'
import { useRooms } from '../composables/useRooms'

const { rooms, loading, error } = useRooms()
</script>

<template>
  <section class="hero">
    <img class="hero-photo" :src="coastPlaceholder" alt="바다와 해안 언덕을 그린 임시 일러스트" />
    <div class="hero-shade"></div>
    <div class="hero-content">
      <p class="eyebrow light-eyebrow"><span></span> 바다 가까이, 나만의 쉼표</p>
      <h1>파도 소리에 기대어<br />하루를 쉬어가다</h1>
      <p class="hero-description">
        복잡한 일상은 잠시 내려놓고<br />
        푸른 바다와 함께 느린 하루를 만나보세요.
      </p>
      <RouterLink to="/rooms" class="hero-link">객실 둘러보기 <span>↓</span></RouterLink>
    </div>
    <div class="hero-caption">
      <span>바다 곁의 쉼</span>
      <span>나만 알고 싶은 바다의 하루</span>
    </div>
    <div class="hero-index"><span>01</span><i></i> 03</div>
  </section>

  <section class="home-booking">
    <div>
      <span class="section-kicker">나의 머무름</span>
      <h2>머무를 날을 골라보세요</h2>
    </div>
    <p>원하는 객실과 날짜를 확인하고 편하게 예약을 신청해 보세요.</p>
    <RouterLink class="button-dark" to="/booking">예약 가능 객실 찾기 <span>↗</span></RouterLink>
  </section>

  <section class="rooms-section section-pad">
    <div class="section-heading">
      <div>
        <p class="section-kicker">객실 미리보기</p>
        <h2>머물고 싶은 곳,<br class="mobile-break" /> 당신의 바다</h2>
      </div>
      <RouterLink class="text-link heading-link" to="/rooms">모든 객실 보기 <span>→</span></RouterLink>
    </div>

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
              <h3>{{ room.name }}</h3>
            </div>
            <RouterLink class="room-arrow" :to="`/rooms/${room.id}`" :aria-label="`${room.name} 자세히 보기`">↗</RouterLink>
          </div>
          <p class="room-description">{{ room.description }}</p>
          <div class="room-meta">
            <span>최대 {{ room.capacity }}인</span>
            <span>·</span>
            <span>1박 {{ new Intl.NumberFormat('ko-KR').format(room.nightly_rate) }}원부터</span>
          </div>
        </div>
      </article>
    </div>
    <p v-if="rooms.length" class="rooms-footnote">객실명, 요금, 소개와 이미지는 모두 임시 정보입니다.</p>
  </section>

  <section class="home-about">
    <div class="home-about-art" role="img" aria-label="바다와 언덕의 임시 일러스트">
      <div class="about-art-sun"></div>
      <div class="about-art-hill hill-back"></div>
      <div class="about-art-hill hill-front"></div>
      <div class="about-art-water"></div>
      <span class="art-stamp">바다 곁의<br />쉼</span>
    </div>
    <div class="home-about-copy">
      <p class="section-kicker">작은 여행</p>
      <h2>바다를 바라보며<br />천천히 채워지는 시간</h2>
      <p>아침에는 잔잔한 파도 소리로 눈을 뜨고,<br />저녁에는 노을 아래 오늘을 돌아보는 곳.</p>
      <RouterLink class="text-link" to="/about">스테이 더 알아보기 <span>→</span></RouterLink>
    </div>
  </section>

  <section class="closing-cta">
    <p class="section-kicker">바다와 함께하는 하루</p>
    <h2>바다가 기다리는 하루,<br />지금 만나보세요.</h2>
    <RouterLink to="/booking">객실 예약하기 <span>↗</span></RouterLink>
  </section>
</template>
