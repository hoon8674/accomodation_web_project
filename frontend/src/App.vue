<script setup>
import { ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'

const route = useRoute()
const mobileMenuOpen = ref(false)

// RouterView의 페이지가 바뀌면 모바일 메뉴를 닫고 새 페이지 맨 위로 이동합니다.
watch(
  () => route.path,
  (toPath, fromPath) => {
    mobileMenuOpen.value = false
    if (fromPath.startsWith('/admin') && toPath.startsWith('/admin')) return
    window.scrollTo({ top: 0, behavior: 'smooth' })
  },
)
</script>

<template>
  <div class="site-shell">
    <div class="temporary-banner">
      <span class="temporary-dot"></span>
      현재 보이는 숙소 정보와 이미지는 임시 콘텐츠입니다
    </div>

    <header class="site-header">
      <RouterLink class="brand" to="/" aria-label="파도담 스테이 홈">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 36 36" fill="none">
            <path d="M3 22.5c4.3 0 4.3-4 8.6-4s4.3 4 8.6 4 4.3-4 8.6-4 4.3 4 8.6 4" />
            <path d="M3 29c4.3 0 4.3-4 8.6-4s4.3 4 8.6 4 4.3-4 8.6-4 4.3 4 8.6 4" />
            <path d="m12 15 6-9 6 9" />
          </svg>
        </span>
        <span class="brand-copy">
          <strong>파도담 스테이</strong>
          <small>파도와 쉼이 머무는 곳</small>
        </span>
      </RouterLink>

      <button
        class="menu-toggle"
        type="button"
        :aria-expanded="mobileMenuOpen"
        aria-label="메뉴 열기"
        @click="mobileMenuOpen = !mobileMenuOpen"
      >
        <span></span><span></span>
      </button>

      <nav class="main-nav" :class="{ 'is-open': mobileMenuOpen }" aria-label="주요 메뉴">
        <RouterLink to="/rooms">객실 안내</RouterLink>
        <RouterLink to="/about">스테이 소개</RouterLink>
        <RouterLink to="/guide">이용 안내</RouterLink>
        <RouterLink class="nav-booking" to="/booking">
          예약하기 <span aria-hidden="true">↗</span>
        </RouterLink>
      </nav>
    </header>

    <main>
      <RouterView />
    </main>

    <footer class="site-footer">
      <RouterLink class="brand footer-brand" to="/">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 36 36" fill="none">
            <path d="M3 22.5c4.3 0 4.3-4 8.6-4s4.3 4 8.6 4 4.3-4 8.6-4 4.3 4 8.6 4" />
            <path d="M3 29c4.3 0 4.3-4 8.6-4s4.3 4 8.6 4 4.3-4 8.6-4 4.3 4 8.6 4" />
            <path d="m12 15 6-9 6 9" />
          </svg>
        </span>
        <span class="brand-copy"><strong>파도담 스테이</strong><small>파도와 쉼이 머무는 곳</small></span>
      </RouterLink>
      <div class="footer-info">
        <span>경상북도 포항시 ○○구 ○○길 00</span>
        <span>대표자 홍길동 · 사업자등록번호 000-00-00000</span>
        <span>문의 010-0000-0000</span>
        <RouterLink to="/admin">관리자</RouterLink>
      </div>
      <p class="copyright">© 2026 파도담 스테이. 임시 콘텐츠입니다.</p>
    </footer>
  </div>
</template>
