<script setup>
import { computed, onActivated, ref } from 'vue'
import AdminPageHeader from '../components/AdminPageHeader.vue'

const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const viewState = ref('checking')
const message = ref('')
const rooms = ref([])
const groups = ref([])
const groupName = ref('')
const selectedRoomIds = ref([])
const editingGroupId = ref('')
const saving = ref(false)
const selectedRoomNames = computed(() => (
  rooms.value
    .filter((room) => selectedRoomIds.value.includes(room.id))
    .map((room) => room.name)
))

onActivated(load)

function todayValue() {
  const now = new Date()
  const localDate = new Date(now.getTime() - now.getTimezoneOffset() * 60_000)
  return localDate.toISOString().slice(0, 10)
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
  return readResponse(await fetch(`${apiBase}${path}`, {
    ...options,
    credentials: 'include',
  }))
}

async function load() {
  const alreadyAuthenticated = viewState.value === 'authenticated'
  if (!alreadyAuthenticated) viewState.value = 'checking'
  message.value = ''
  try {
    const date = todayValue()
    const query = new URLSearchParams({ start_date: date, end_date: date })
    const calendar = await api(`/api/admin/calendar?${query}`)
    rooms.value = calendar.rooms
    groups.value = await api('/api/admin/room-groups')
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

function clearForm() {
  groupName.value = ''
  selectedRoomIds.value = []
  editingGroupId.value = ''
}

function editGroup(group) {
  editingGroupId.value = group.id
  groupName.value = group.name
  selectedRoomIds.value = [...group.room_ids]
  message.value = ''
}

async function saveGroup() {
  message.value = ''
  if (!groupName.value.trim()) {
    message.value = '그룹 이름을 입력해 주세요.'
    return
  }
  if (!selectedRoomIds.value.length) {
    message.value = '그룹에 포함할 객실을 한 개 이상 선택해 주세요.'
    return
  }
  saving.value = true
  try {
    const editing = Boolean(editingGroupId.value)
    const savedGroup = await api(
      editing
        ? `/api/admin/room-groups/${encodeURIComponent(editingGroupId.value)}`
        : '/api/admin/room-groups',
      {
        method: editing ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: groupName.value.trim(),
          room_ids: selectedRoomIds.value,
        }),
      },
    )
    const updatedGroup = {
      ...savedGroup,
      room_names: rooms.value
        .filter((room) => savedGroup.room_ids.includes(room.id))
        .map((room) => room.name),
    }
    groups.value = editing
      ? groups.value.map((group) => group.id === editingGroupId.value ? updatedGroup : group)
      : [...groups.value, updatedGroup]
    clearForm()
  } catch (error) {
    message.value = error.message
  } finally {
    saving.value = false
  }
}

async function deleteGroup(group) {
  message.value = ''
  try {
    await api(`/api/admin/room-groups/${encodeURIComponent(group.id)}`, { method: 'DELETE' })
    if (editingGroupId.value === group.id) clearForm()
    groups.value = groups.value.filter((item) => item.id !== group.id)
  } catch (error) {
    message.value = error.message
  }
}

async function signOut() {
  message.value = ''
  try {
    await api('/api/admin/logout', { method: 'POST' })
    groups.value = []
    rooms.value = []
    viewState.value = 'logged-out'
  } catch (error) {
    message.value = error.message
  }
}
</script>

<template>
  <section class="admin-page admin-dashboard">
    <AdminPageHeader
      title="객실 그룹 관리"
      description="객실을 그룹으로 묶어 기간 요금이나 예약 차단을 한 번에 설정합니다."
      :authenticated="viewState === 'authenticated'"
      :show-nav="false"
      @logout="signOut"
    />

    <p v-if="message" class="admin-message" role="alert">{{ message }}</p>
    <div v-if="viewState === 'checking'" class="admin-feedback" aria-live="polite">관리자 인증을 확인하고 있습니다...</div>
    <div v-else-if="viewState === 'logged-out'" class="admin-feedback">
      객실 그룹을 관리하려면 관리자 로그인이 필요합니다.
      <RouterLink class="button-outline" to="/admin">관리자 로그인으로 이동</RouterLink>
    </div>
    <div v-else-if="viewState === 'error'" class="admin-feedback">
      <p>객실 그룹을 불러오지 못했습니다.</p>
      <button class="button-dark" type="button" @click="load">다시 시도</button>
    </div>

    <div v-else class="room-groups-layout">
      <section class="calendar-detail-panel room-group-editor">
        <div class="calendar-toolbar">
          <div>
            <p class="section-kicker">{{ editingGroupId ? '그룹 수정' : '새 그룹' }}</p>
            <h2>{{ editingGroupId ? '객실 그룹 편집' : '객실 그룹 만들기' }}</h2>
          </div>
        </div>
        <form class="management-form settings-period-form" @submit.prevent="saveGroup">
          <label>그룹 이름
            <input v-model.trim="groupName" maxlength="80" required placeholder="예: 바다 전망 객실" />
          </label>
          <fieldset class="room-group-choices">
            <legend>포함할 객실을 선택해 주세요</legend>
            <label v-for="room in rooms" :key="room.id" class="room-group-choice">
              <input v-model="selectedRoomIds" type="checkbox" :value="room.id" />
              <span><strong>{{ room.name }}</strong><small>{{ room.capacity }}인 · 주중 {{ (room.weekday_rate ?? room.nightly_rate).toLocaleString('ko-KR') }}원 / 주말 {{ (room.weekend_rate ?? room.nightly_rate).toLocaleString('ko-KR') }}원</small></span>
            </label>
          </fieldset>
          <p v-if="selectedRoomNames.length" class="room-group-selection">선택됨: {{ selectedRoomNames.join(', ') }}</p>
          <div class="room-group-form-actions">
            <button class="button-dark" type="submit" :disabled="saving">
              {{ saving ? '저장 중...' : editingGroupId ? '그룹 수정' : '그룹 만들기' }}
            </button>
            <button v-if="editingGroupId" class="button-outline" type="button" @click="clearForm">취소</button>
          </div>
        </form>
      </section>

      <section class="calendar-detail-panel room-group-list">
        <div class="calendar-toolbar">
          <div>
            <p class="section-kicker">저장된 그룹</p>
            <h2>객실 그룹 목록</h2>
          </div>
        </div>
        <ul v-if="groups.length" class="management-list">
          <li v-for="group in groups" :key="group.id">
            <span>
              <strong>{{ group.name }} · {{ group.room_ids.length }}개 객실</strong>
              <small>{{ group.room_names.join(', ') }}</small>
            </span>
            <div class="room-group-actions">
              <button class="button-outline" type="button" @click="editGroup(group)">수정</button>
              <button class="button-outline" type="button" @click="deleteGroup(group)">삭제</button>
            </div>
          </li>
        </ul>
        <p v-else class="management-empty">아직 만든 객실 그룹이 없습니다.</p>
      </section>
    </div>
  </section>
</template>
