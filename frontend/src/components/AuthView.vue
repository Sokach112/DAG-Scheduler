<template>
  <div class="min-h-screen bg-[#f7f8fa] flex items-center justify-center p-6">
    <div class="w-full max-w-sm bg-white border border-gray-200 rounded-xl shadow-sm p-7">
      <div class="flex items-center gap-2 mb-6">
        <div class="bg-blue-600 text-white p-1.5 rounded-md">
          <Activity class="w-5 h-5" />
        </div>
        <div>
          <p class="font-bold text-gray-800 tracking-tight">DAG Scheduler</p>
          <p class="text-[11px] text-gray-400">{{ subtitle }}</p>
        </div>
      </div>

      <h1 class="text-xl font-semibold text-gray-800">{{ title }}</h1>
      <p class="text-xs text-gray-500 mt-1">{{ description }}</p>
      <p v-if="inviteEmail" class="text-xs text-blue-700 bg-blue-50 rounded-md px-2 py-1 mt-2">
        Invitation for {{ inviteEmail }}
      </p>

      <form class="mt-5 flex flex-col gap-3" @submit.prevent="submit">
        <label v-if="mode === 'setup' && bootstrapTokenRequired" class="text-xs text-gray-600">
          Setup token
          <input v-model="bootstrapToken" type="password" class="mt-1 w-full border border-gray-300 rounded-md px-3 py-2 text-sm" placeholder="Deployment setup token" />
        </label>

        <template v-if="mode === 'forgot'">
          <label class="text-xs text-gray-600">
            Username or email
            <input v-model="identifier" class="mt-1 w-full border border-gray-300 rounded-md px-3 py-2 text-sm" placeholder="username or email" />
          </label>
        </template>

        <template v-else-if="mode === 'mfa'">
          <label class="text-xs text-gray-600">
            Authentication code
            <input v-model="mfaCode" inputmode="numeric" maxlength="6" class="mt-1 w-full border border-gray-300 rounded-md px-3 py-2 text-sm tracking-widest" placeholder="123456" />
          </label>
        </template>

        <template v-else>
          <label v-if="mode !== 'reset'" class="text-xs text-gray-600">
            Username
            <input v-model="username" autocomplete="username" class="mt-1 w-full border border-gray-300 rounded-md px-3 py-2 text-sm" placeholder="username" />
          </label>

          <label v-if="mode === 'setup' || mode === 'invite'" class="text-xs text-gray-600">
            Display name
            <input v-model="displayName" class="mt-1 w-full border border-gray-300 rounded-md px-3 py-2 text-sm" placeholder="Your name" />
          </label>

          <label class="text-xs text-gray-600">
            {{ mode === 'reset' ? 'New password' : 'Password' }}
            <input v-model="password" type="password" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" class="mt-1 w-full border border-gray-300 rounded-md px-3 py-2 text-sm" placeholder="At least 8 characters" />
          </label>

          <label v-if="mode !== 'login'" class="text-xs text-gray-600">
            Confirm password
            <input v-model="confirmPassword" type="password" autocomplete="new-password" class="mt-1 w-full border border-gray-300 rounded-md px-3 py-2 text-sm" placeholder="Repeat password" />
          </label>
        </template>

        <p v-if="error || localError" class="text-xs text-red-600">{{ error || localError }}</p>
        <p v-if="notice" class="text-xs text-green-700 bg-green-50 border border-green-100 rounded-md px-2 py-1">{{ notice }}</p>

        <button type="submit" :disabled="loading" class="mt-2 w-full px-4 py-2 text-sm font-medium text-white bg-blue-600 rounded-md hover:bg-blue-700 disabled:opacity-50">
          {{ loading ? 'Please wait…' : actionLabel }}
        </button>
      </form>

      <div v-if="mode === 'login'" class="mt-3 flex flex-col gap-2">
        <button @click="$emit('forgot')" class="text-xs text-gray-500 hover:text-blue-600">Forgot password?</button>
        <button v-if="ssoEnabled" @click="$emit('sso')" class="w-full px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-md hover:bg-gray-50">
          Continue with SSO
        </button>
      </div>
      <button v-if="mode !== 'login'" @click="$emit('back')" class="mt-3 text-xs text-gray-500 hover:text-blue-600">Back to sign in</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Activity } from 'lucide-vue-next'

const props = defineProps<{
  mode: string
  token?: string
  inviteEmail?: string
  ssoEnabled?: boolean
  bootstrapTokenRequired?: boolean
  loading: boolean
  error: string
  notice?: string
}>()

const emit = defineEmits(['submit', 'forgot', 'sso', 'back'])

const username = ref('')
const displayName = ref('')
const identifier = ref('')
const password = ref('')
const mfaCode = ref('')
const bootstrapToken = ref('')
const confirmPassword = ref('')
const localError = ref('')

const title = computed(() => ({
  login: 'Welcome back',
  setup: 'Create the administrator account',
  invite: 'Accept your invitation',
  reset: 'Set a new password',
  forgot: 'Reset your password',
  mfa: 'Two-factor authentication'
}[props.mode] || 'Welcome'))
const subtitle = computed(() => ({
  login: 'Sign in to continue',
  setup: 'First-time setup',
  invite: 'Join DAG Scheduler',
  reset: 'Choose a new password',
  forgot: 'Request a reset link',
  mfa: 'One more step'
}[props.mode] || ''))
const description = computed(() => ({
  login: 'Use the account provided by your administrator.',
  setup: 'This account will own existing workspaces and manage users.',
  invite: 'Choose a username and password to finish joining.',
  reset: 'Enter and confirm your new password.',
  forgot: 'Enter your username or email. If an account exists, a reset link will be sent.',
  mfa: 'Enter the 6-digit code from your authenticator app.'
}[props.mode] || ''))
const actionLabel = computed(() => ({
  login: 'Sign in',
  setup: 'Create admin account',
  invite: 'Accept invitation',
  reset: 'Update password',
  forgot: 'Send reset link',
  mfa: 'Verify code'
}[props.mode] || 'Continue'))

const submit = () => {
  localError.value = ''
  if (props.mode === 'mfa') {
    if (!/^\d{6}$/.test(mfaCode.value.trim())) localError.value = 'Enter the 6-digit code.'
    else emit('submit', { code: mfaCode.value.trim() })
    return
  }
  if (props.mode === 'forgot') {
    if (!identifier.value.trim()) localError.value = 'Username or email is required.'
    else emit('submit', { identifier: identifier.value.trim() })
    return
  }
  if ((props.mode === 'login' || props.mode === 'setup' || props.mode === 'invite') && !username.value.trim()) {
    localError.value = 'Username is required.'
    return
  }
  if (password.value.length < 8) {
    localError.value = 'Password must be at least 8 characters.'
    return
  }
  if (props.mode !== 'login' && password.value !== confirmPassword.value) {
    localError.value = 'Passwords do not match.'
    return
  }
  emit('submit', {
    username: username.value.trim(),
    displayName: displayName.value.trim(),
    password: password.value,
    token: props.token,
    bootstrapToken: bootstrapToken.value
  })
}
</script>
