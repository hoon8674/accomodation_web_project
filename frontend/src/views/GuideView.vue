<template>
  <section class="page-intro">
    <p class="section-kicker">이용 안내</p>
    <h1>여행의 시작을<br />함께 준비해요</h1>
    <p>푸른고래카라반캠핑장의 위치와 방문 안내를 확인해 주세요.</p>
  </section>

  <section class="guide-page section-pad">
    <div class="guide-copy">
      <p class="section-kicker">찾아오시는 길</p>
      <h2>푸른고래카라반캠핑장</h2>
      <p>경상북도 포항시 남구 장기면 동해안로 2784</p>
      <a class="text-link" href="https://map.naver.com/p/search/푸른고래카라반캠핑장" target="_blank" rel="noreferrer">네이버 지도에서 위치 확인 <span>↗</span></a>
    </div>
    <div class="guide-details">
      <div class="guide-row">
        <span>위치</span>
        <strong>경상북도 포항시 남구 장기면 동해안로 2784</strong>
      </div>
      <div class="guide-row">
        <span>체크인</span>
        <strong>오후 3:00 이후</strong>
      </div>
      <div class="guide-row">
        <span>체크아웃</span>
        <strong>오전 11:00 이전</strong>
      </div>
      <div class="guide-row">
        <span>문의</span>
        <strong>010-0000-0000 (임시 번호)</strong>
      </div>
      <div class="guide-row">
        <span>이용 수칙</span>
        <strong>예약 인원 외 방문 및 숙박 불가 (임시)</strong>
      </div>
      <p class="guide-note">숙소명과 위치 정보는 푸른고래카라반캠핑장 기준입니다.</p>
    </div>
  </section>

  <section class="location-map-section section-pad">
    <div class="section-heading">
      <div>
        <p class="section-kicker">위치 안내</p>
        <h2>지도에서 위치 확인</h2>
      </div>
    </div>
    <NaverLocationMap />
  </section>

  <section class="guide-reservation">
    <p class="section-kicker">예약 안내</p>
    <h2>머무를 날짜와 객실을 확인해 보세요.</h2>
    <RouterLink class="button-dark" to="/booking">예약 가능 객실 찾기 <span>→</span></RouterLink>
  </section>
</template>

<script setup>
import { RouterLink } from 'vue-router'
import NaverLocationMap from '../components/NaverLocationMap.vue'
</script>
