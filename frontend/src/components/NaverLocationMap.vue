<script setup>
import { onMounted, ref } from 'vue'

const clientId = import.meta.env.VITE_NAVER_MAP_CLIENT_ID
const mapElement = ref(null)
const mapStatus = ref('')
const address = '경상북도 포항시 남구 장기면 동해안로 2784'
const placeName = '푸른고래카라반캠핑장'

onMounted(showMap)

function loadNaverMaps() {
  if (window.naver?.maps?.Service) return Promise.resolve(window.naver.maps)

  const waitForService = () => new Promise((resolve, reject) => {
    const timeout = window.setTimeout(() => {
      window.clearInterval(interval)
      reject(new Error('네이버 지도 API 인증에 실패했습니다. 클라이언트 ID와 허용 도메인을 확인해 주세요.'))
    }, 10000)
    const interval = window.setInterval(() => {
      if (window.naver?.maps?.Service) {
        window.clearTimeout(timeout)
        window.clearInterval(interval)
        resolve(window.naver.maps)
      }
    }, 50)
  })

  const existingScript = document.querySelector('script[data-naver-maps]')
  if (existingScript) {
    return waitForService()
  }

  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.dataset.naverMaps = 'true'
    script.src = `https://oapi.map.naver.com/openapi/v3/maps.js?ncpKeyId=${encodeURIComponent(clientId)}&submodules=geocoder`
    script.async = true
    script.onload = () => waitForService().then(resolve, reject)
    script.onerror = () => reject(new Error('네이버 지도 API를 불러오지 못했습니다.'))
    document.head.append(script)
  })
}

async function showMap() {
  if (!clientId) {
    mapStatus.value = '네이버 지도 API 클라이언트 ID를 설정하면 이곳에 지도가 표시됩니다.'
    return
  }

  try {
    const maps = await loadNaverMaps()
    maps.Service.geocode({ query: address }, (status, response) => {
      if (status !== maps.Service.Status.OK) {
        mapStatus.value = '네이버 주소 검색 API 요청이 거부되었습니다. 네이버 클라우드에서 Geocoding API 권한과 클라이언트 설정을 확인해 주세요.'
        return
      }

      if (!response.v2.addresses.length) {
        mapStatus.value = '주소를 지도에서 찾지 못했습니다. 주소를 확인해 주세요.'
        return
      }

      const result = response.v2.addresses[0]
      const position = new maps.LatLng(Number(result.y), Number(result.x))
      const map = new maps.Map(mapElement.value, { center: position, zoom: 16 })
      const marker = new maps.Marker({ map, position })
      const infoWindow = new maps.InfoWindow({
        content: `<div class="naver-map-info">${placeName}</div>`,
        borderWidth: 0,
        backgroundColor: 'transparent',
        disableAnchor: true,
      })
      infoWindow.open(map, marker)
      mapStatus.value = ''
    })
  } catch (error) {
    mapStatus.value = error.message
  }
}
</script>

<template>
  <div class="naver-location-map">
    <div ref="mapElement" class="naver-map-canvas" role="img" :aria-label="`${placeName} 위치 지도`"></div>
    <p v-if="mapStatus" class="naver-map-status" role="status">{{ mapStatus }}</p>
    <a
      class="naver-map-link"
      :href="`https://map.naver.com/p/search/${encodeURIComponent(placeName)}`"
      target="_blank"
      rel="noreferrer"
    >네이버 지도에서 크게 보기 <span aria-hidden="true">↗</span></a>
  </div>
</template>
