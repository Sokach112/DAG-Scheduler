<template>
  <div v-if="isOpen" class="fixed inset-0 bg-black/40 flex items-center justify-center z-[116]">
    <div class="bg-white rounded-xl shadow-xl w-[520px] max-h-[88vh] flex flex-col">
      <div class="px-6 py-4 border-b border-gray-100 flex justify-between items-center">
        <div>
          <h3 class="text-lg font-semibold text-gray-800">Account security</h3>
          <p class="text-[11px] text-gray-400">Password and two-factor authentication.</p>
        </div>
        <button @click="$emit('close')" class="text-gray-400 hover:text-gray-600 text-xl leading-none">×</button>
      </div>

      <div class="p-5 overflow-y-auto flex flex-col gap-5">
        <div class="border border-gray-200 rounded-lg p-3">
          <p class="text-xs font-semibold text-gray-700 mb-2">Change password</p>
          <input v-model="currentPassword" type="password" placeholder="Current password" class="w-full border rounded-md px-2.5 py-1.5 text-xs mb-2" />
          <input v-model="newPassword" type="password" placeholder="New password (8+ chars)" class="w-full border rounded-md px-2.5 py-1.5 text-xs" />
          <button @click="changePassword" :disabled="busy" class="mt-2 px-3 py-1.5 text-xs font-medium text-white bg-blue-600 rounded-md disabled:opacity-50">Update password</button>
        </div>

        <div class="border border-gray-200 rounded-lg p-3">
          <div class="flex items-center justify-between">
            <p class="text-xs font-semibold text-gray-700">Two-factor authentication</p>
            <span class="text-[10px] px-1.5 py-0.5 rounded" :class="mfaEnabled ? 'bg-green-50 text-green-700' : 'bg-gray-100 text-gray-500'">
              {{ mfaEnabled ? 'enabled' : 'disabled' }}
            </span>
          </div>

          <template v-if="!mfaEnabled">
            <p class="text-[11px] text-gray-500 mt-2">Use an authenticator app with a TOTP secret.</p>
            <button v-if="!secret" @click="startMfaSetup" :disabled="busy" class="mt-2 px-3 py-1.5 text-xs font-medium text-blue-600 border border-blue-200 rounded-md">Start setup</button>
            <div v-else class="mt-2">
              <p class="text-[10px] text-gray-400">Secret</p>
              <code class="block text-[11px] bg-gray-50 border rounded px-2 py-1 break-all">{{ secret }}</code>
              <input v-model="mfaCode" inputmode="numeric" maxlength="6" placeholder="6-digit code" class="mt-2 w-full border rounded-md px-2.5 py-1.5 text-xs" />
              <button @click="enableMfa" :disabled="busy" class="mt-2 px-3 py-1.5 text-xs font-medium text-white bg-blue-600 rounded-md">Enable MFA</button>
            </div>
          </template>

          <template v-else>
            <input v-model="disablePassword" type="password" placeholder="Password to disable MFA" class="mt-2 w-full border rounded-md px-2.5 py-1.5 text-xs" />
            <button @click="disableMfa" :disabled="busy" class="mt-2 px-3 py-1.5 text-xs font-medium text-red-600 border border-red-200 rounded-md">Disable MFA</button>
          </template>
        </div>

        <p v-if="error" class="text-xs text-red-600">{{ error }}</p>
        <p v-if="notice" class="text-xs text-green-700 bg-green-50 border border-green-100 rounded-md px-2 py-1 break-all">{{ notice }}</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

const props = defineProps<{
  isOpen: boolean
  user: any
}>()

const emit = defineEmits(['close', 'updated'])

const error = ref('')
const notice = ref('')
const busy = ref(false)
const mfaEnabled = ref(false)
const secret = ref('')
const mfaCode = ref('')
const currentPassword = ref('')
const newPassword = ref('')
const disablePassword = ref('')

const readError = async (res: Response) => {
  try {
    const body = await res.json()
    return typeof body?.error?.detail === 'string'
      ? body.error.detail : `Request failed (${res.status})`
  } catch {
    return `Request failed (${res.status})`
  }
}

const call = async (url: string, body: any, method = 'POST') => {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    })
    if (!res.ok) throw new Error(await readError(res))
    return await res.json()
  } finally {
    busy.value = false
  }
}

const startMfaSetup = async () => {
  try {
    const body = await call('/api/auth/mfa/setup', {})
    secret.value = body.secret
  } catch (err) { error.value = err instanceof Error ? err.message : String(err) }
}

const enableMfa = async () => {
  try {
    await call('/api/auth/mfa/enable', { code: mfaCode.value.trim() })
    mfaEnabled.value = true
    secret.value = ''
    mfaCode.value = ''
    emit('updated', { mfa_enabled: true })
  } catch (err) { error.value = err instanceof Error ? err.message : String(err) }
}

const disableMfa = async () => {
  try {
    await call('/api/auth/mfa/disable', { password: disablePassword.value })
    mfaEnabled.value = false
    disablePassword.value = ''
    emit('updated', { mfa_enabled: false })
  } catch (err) { error.value = err instanceof Error ? err.message : String(err) }
}

const changePassword = async () => {
  try {
    await call('/api/auth/change-password', {
      current_password: currentPassword.value,
      new_password: newPassword.value
    })
    currentPassword.value = ''
    newPassword.value = ''
    notice.value = 'Password updated.'
  } catch (err) { error.value = err instanceof Error ? err.message : String(err) }
}

watch(() => props.isOpen, open => {
  if (open) {
    error.value = ''
    notice.value = ''
    mfaEnabled.value = Boolean(props.user?.mfa_enabled)
    secret.value = ''
    mfaCode.value = ''
  }
})
</script>
