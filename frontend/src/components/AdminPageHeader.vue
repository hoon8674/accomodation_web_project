<script setup>
import { RouterLink } from 'vue-router'

defineProps({
  title: { type: String, required: true },
  description: { type: String, required: true },
  authenticated: { type: Boolean, default: false },
  refreshing: { type: Boolean, default: false },
  showRefresh: { type: Boolean, default: false },
  showNav: { type: Boolean, default: true },
})

const emit = defineEmits(['logout', 'refresh'])
</script>

<template>
  <header class="admin-page-header">
    <div class="admin-page-header-top">
      <div>
        <p class="section-kicker">운영자 전용</p>
        <h1>{{ title }}</h1>
        <p class="admin-page-description">{{ description }}</p>
      </div>
      <div class="admin-page-header-actions">
        <button
          v-if="showRefresh && authenticated"
          class="admin-refresh-button"
          type="button"
          :disabled="refreshing"
          @click="emit('refresh')"
        >{{ refreshing ? '불러오는 중...' : '새로고침' }}</button>
        <button
          v-if="authenticated"
          class="admin-logout"
          type="button"
          @click="emit('logout')"
        >로그아웃</button>
      </div>
    </div>
    <nav v-if="showNav" class="admin-page-nav" aria-label="관리자 메뉴">
      <RouterLink to="/admin" exact-active-class="is-current">예약 현황</RouterLink>
      <RouterLink to="/admin/base-rates" active-class="is-current">요금 관리</RouterLink>
      <RouterLink to="/admin/pricing" active-class="is-current">기간 요금</RouterLink>
      <RouterLink to="/admin/blocks" active-class="is-current">객실 차단</RouterLink>
      <RouterLink to="/admin/room-groups" active-class="is-current">객실 그룹</RouterLink>
    </nav>
  </header>
</template>
