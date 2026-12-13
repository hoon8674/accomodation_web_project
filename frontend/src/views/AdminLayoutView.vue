<script setup>
import { RouterLink, RouterView } from 'vue-router'
</script>

<template>
  <div class="admin-workspace">
    <nav class="admin-page-nav" aria-label="관리자 메뉴">
      <RouterLink to="/admin" exact-active-class="is-current">예약 현황</RouterLink>
      <RouterLink to="/admin/base-rates" active-class="is-current">요금 관리</RouterLink>
      <RouterLink to="/admin/pricing" active-class="is-current">기간 요금</RouterLink>
      <RouterLink to="/admin/blocks" active-class="is-current">객실 차단</RouterLink>
      <RouterLink to="/admin/room-groups" active-class="is-current">객실 그룹</RouterLink>
    </nav>
    <RouterView v-slot="{ Component }">
      <KeepAlive>
        <component :is="Component" />
      </KeepAlive>
    </RouterView>
  </div>
</template>
