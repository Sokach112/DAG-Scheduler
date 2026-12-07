<template>
  <div v-if="isOpen" class="fixed inset-0 bg-black/40 flex items-center justify-center z-[120]">
    <div class="bg-white rounded-xl shadow-xl w-[430px] overflow-hidden">
      <div class="px-5 py-4 border-b border-gray-100 flex justify-between items-center">
        <div>
          <h3 class="text-base font-semibold text-gray-800">Edit profile</h3>
          <p class="text-[11px] text-gray-400 mt-0.5">Your name and contact details.</p>
        </div>
        <button @click="$emit('close')" class="text-gray-400 hover:text-gray-600 text-xl leading-none">×</button>
      </div>

      <form @submit.prevent="save" class="p-5 flex flex-col gap-4">
        <div class="flex items-center gap-3">
          <div class="w-12 h-12 rounded-full bg-blue-100 text-blue-700 flex items-center justify-center text-lg font-semibold">
            {{ (form.display_name || user?.username || '?').slice(0, 1).toUpperCase() }}
          </div>
          <div class="min-w-0">
            <p class="text-sm font-medium text-gray-800 truncate">@{{ user?.username }}</p>
            <p class="text-[11px] text-gray-400">Username cannot be changed.</p>
          </div>
        </div>

        <div>
          <label class="block text-xs font-medium text-gray-700 mb-1">Display name</label>
          <input
            v-model="form.display_name"
            maxlength="80"
            class="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-blue-500"
            placeholder="Your name"
          />
          <p v-if="errors.display_name" class="text-xs text-red-500 mt-1">{{ errors.display_name }}</p>
        </div>

        <div>
          <label class="block text-xs font-medium text-gray-700 mb-1">Email</label>
          <input
            v-model="form.email"
            type="email"
            maxlength="254"
            class="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-blue-500"
            placeholder="you@example.com"
          />
          <p class="text-[11px] text-gray-400 mt-1">Used for account recovery and notifications.</p>
          <p v-if="errors.email" class="text-xs text-red-500 mt-1">{{ errors.email }}</p>
        </div>

        <p v-if="errors.form" class="text-xs text-red-600">{{ errors.form }}</p>

        <div class="flex justify-end gap-2 pt-1">
          <button type="button" @click="$emit('close')" class="px-3 py-1.5 text-xs border rounded-md bg-white hover:bg-gray-50">Cancel</button>
          <button type="submit" :disabled="saving" class="px-3 py-1.5 text-xs text-white bg-blue-600 rounded-md hover:bg-blue-700 disabled:opacity-50">
            {{ saving ? 'Saving…' : 'Save profile' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, watch } from 'vue'

const props = defineProps<{
  isOpen: boolean
  user: any
}>()
const emit = defineEmits(['close', 'saved'])

const form = reactive({ display_name: '', email: '' })
const errors = reactive<Record<string, string>>({})
const saving = ref(false)

const reset = () => {
  form.display_name = props.user?.display_name || ''
  form.email = props.user?.email || ''
  for (const key of Object.keys(errors)) delete errors[key]
}

watch(() => props.isOpen, open => {
  if (open) reset()
})

const save = async () => {
  for (const key of Object.keys(errors)) delete errors[key]
  if (!form.display_name.trim()) {
    errors.display_name = 'Display name is required.'
    return
  }
  saving.value = true
  try {
    const res = await fetch('/api/auth/profile', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        display_name: form.display_name.trim(),
        email: form.email.trim() || null
      })
    })
    if (!res.ok) {
      try {
        const body = await res.json()
        const detail = body?.error?.detail
        if (typeof detail === 'string') errors.form = detail
        else errors.form = `Request failed (${res.status})`
      } catch {
        errors.form = `Request failed (${res.status})`
      }
      return
    }
    emit('saved', await res.json())
  } catch {
    errors.form = 'Network error. Try again.'
  } finally {
    saving.value = false
  }
}
</script>
