<script setup lang="ts">
defineProps<{ level?: number }>();
</script>
<template>
  <div class="orb-plate" aria-hidden="true" :style="{ '--signal': Math.min(1, Math.max(0, level ?? 0)) }">
    <div class="orb-grid"/><div class="orb-orbit"/><div class="orb-core"/>
  </div>
</template>
<style scoped>
.orb-plate{position:relative;display:grid;place-items:center;aspect-ratio:1;isolation:isolate;overflow:hidden;--signal:0;mask-image:radial-gradient(ellipse,#000 61%,transparent 76%)}
.orb-grid{position:absolute;inset:0;background:radial-gradient(ellipse at center,rgb(44 99 96/.16),transparent 58%),repeating-linear-gradient(0deg,transparent 0 29px,rgb(134 197 208/.08) 29px 30px),repeating-linear-gradient(90deg,transparent 0 29px,rgb(134 197 208/.08) 29px 30px);mask-image:radial-gradient(ellipse,#000 36%,transparent 74%)}
.orb-orbit{position:absolute;width:89%;aspect-ratio:1;border:1px solid rgb(85 255 207/.22);border-radius:50%;transform:rotate(-25deg) scaleY(.48);box-shadow:0 0 18px rgb(0 255 203/.13),inset 0 0 18px rgb(0 255 203/.13)}
.orb-core{position:relative;width:60%;aspect-ratio:1;border-radius:50%;transform:scale(calc(1 + var(--signal)*.09));border:1px solid rgb(175 255 223/.48);box-shadow:inset -24px -28px 58px #050816,0 0 calc(55px + 42px * var(--signal)) rgb(74 244 193/.27);background:repeating-linear-gradient(105deg,transparent 0 3px,rgb(130 255 231/.06) 4px 5px),radial-gradient(ellipse at 35% 23%,#baffdc 0%,#53dca5 7%,#227776 23%,transparent 44%),radial-gradient(ellipse at 68% 73%,#256f79 0%,#204852 18%,transparent 48%),radial-gradient(ellipse at 45% 40%,#163943 0%,#141932 52%,#090a16 72%)}
.orb-core::after{content:"";position:absolute;inset:7%;border-radius:50%;background:repeating-radial-gradient(ellipse at 40% 32%,transparent 0 6px,rgb(178 255 222/.12) 7px 8px);transform:rotate(-26deg);mask-image:linear-gradient(120deg,#000,transparent 62%)}
</style>
