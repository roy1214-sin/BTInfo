<template>
  <div class="toast-host">
    <transition-group name="toast">
      <div
        v-for="t in toasts"
        :key="t.id"
        class="toast"
        :class="t.type"
        role="status"
        @click="removeToast(t.id)"
      >
        <span class="toast-msg">{{ t.msg }}</span>
        <button class="toast-close" title="关闭" @click.stop="removeToast(t.id)">×</button>
      </div>
    </transition-group>
  </div>
</template>

<script setup>
import { toasts, removeToast } from '../composables/useToast'
</script>
