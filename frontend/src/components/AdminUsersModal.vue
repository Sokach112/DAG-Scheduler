<template>
  <div v-if="isOpen" class="fixed inset-0 bg-black/40 flex items-center justify-center z-[115]">
    <div class="bg-white rounded-xl shadow-xl w-[680px] max-h-[88vh] flex flex-col">
      <div class="px-6 py-4 border-b border-gray-100 flex justify-between items-center">
        <div>
          <h3 class="text-lg font-semibold text-gray-800">Users & invitations</h3>
          <p class="text-[11px] text-gray-400">Accounts are admin-created. Invitations add a user to a workspace.</p>
        </div>
        <button @click="$emit('close')" class="text-gray-400 hover:text-gray-600 text-xl leading-none">×</button>
      </div>

      <div class="p-5 overflow-y-auto flex flex-col gap-4">
        <div class="border border-gray-200 rounded-lg p-3">
          <p class="text-xs font-semibold text-gray-700 mb-2">Create account</p>
          <div class="grid grid-cols-2 gap-2">
            <input v-model="username" placeholder="username" class="border rounded-md px-2.5 py-1.5 text-xs" />
            <input v-model="displayName" placeholder="Display name" class="border rounded-md px-2.5 py-1.5 text-xs" />
            <input v-model="email" placeholder="Email (optional)" class="border rounded-md px-2.5 py-1.5 text-xs" />
            <input v-model="password" type="password" placeholder="Initial password (8+ chars)" class="border rounded-md px-2.5 py-1.5 text-xs" />
            <label class="flex items-center gap-2 text-xs text-gray-600">
              <input v-model="isAdmin" type="checkbox" /> Administrator
            </label>
            <select v-model="targetOrg" class="border rounded-md px-2 py-1.5 text-xs bg-white">
              <option v-for="org in organizations" :key="org.org_id" :value="org.org_id">
                {{ org.name }}
              </option>
            </select>
          </div>
          <div class="flex justify-end mt-2">
            <button @click="createUser" :disabled="busy" class="px-3 py-1.5 text-xs font-medium text-white bg-blue-600 rounded-md disabled:opacity-50">
              Create user
            </button>
          </div>
        </div>

        <div v-if="user?.is_superadmin" class="border border-gray-200 rounded-lg p-3">
          <p class="text-xs font-semibold text-gray-700 mb-2">Create organization</p>
          <div class="flex gap-2">
            <input v-model="newOrgName" placeholder="Organization name" class="flex-1 border rounded-md px-2.5 py-1.5 text-xs" />
            <button @click="createOrganization" :disabled="busy || !newOrgName.trim()" class="px-3 py-1.5 text-xs font-medium text-white bg-blue-600 rounded-md disabled:opacity-50">Create</button>
          </div>
        </div>

        <p v-if="error" class="text-xs text-red-600">{{ error }}</p>
        <p v-if="notice" class="text-xs text-green-700 bg-green-50 border border-green-100 rounded-md px-2 py-1 break-all">{{ notice }}</p>

        <div class="flex flex-col gap-2">
          <p v-if="loading" class="text-xs text-gray-400 italic">Loading users…</p>
          <div v-for="user in users" :key="user.id" class="flex items-center justify-between border border-gray-200 rounded-md px-3 py-2">
            <div class="min-w-0">
              <p class="text-xs font-medium text-gray-700">
                {{ user.display_name }}
                <span v-if="!user.is_active" class="ml-1 text-[10px] text-red-500">inactive</span>
              </p>
              <p class="text-[10px] text-gray-400 truncate">
                @{{ user.username }}<span v-if="user.email"> · {{ user.email }}</span>
              </p>
            </div>
            <div class="flex items-center gap-1.5 shrink-0">
              <span class="text-[10px] px-1.5 py-0.5 rounded" :class="user.is_admin ? 'bg-blue-50 text-blue-600' : 'bg-gray-100 text-gray-500'">
                {{ user.is_admin ? 'admin' : 'member' }}
              </span>
              <button @click="resetPassword(user)" class="px-2 py-1 text-[10px] border border-amber-200 text-amber-700 bg-amber-50 rounded-md">Reset</button>
              <button v-if="user.mfa_enabled" @click="resetMfa(user)" class="px-2 py-1 text-[10px] border border-gray-200 text-gray-600 rounded-md">Reset MFA</button>
              <button @click="toggleActive(user)" class="px-2 py-1 text-[10px] border rounded-md" :class="user.is_active ? 'border-red-200 text-red-600' : 'border-green-200 text-green-700'">
                {{ user.is_active ? 'Deactivate' : 'Activate' }}
              </button>
            </div>
          </div>
        </div>

        <div class="border border-gray-200 rounded-lg p-3">
          <p class="text-xs font-semibold text-gray-700 mb-2">Invite by email</p>
          <div class="grid grid-cols-2 gap-2">
            <input v-model="inviteEmail" placeholder="email@example.com" class="border rounded-md px-2.5 py-1.5 text-xs" />
            <select v-model="inviteWorkspace" class="border rounded-md px-2 py-1.5 text-xs bg-white">
              <option value="">No workspace access</option>
              <option v-for="workspace in availableWorkspaces" :key="workspace.wsid" :value="workspace.wsid">
                {{ workspace.name }}
              </option>
            </select>
            <select v-model="inviteRole" class="border rounded-md px-2 py-1.5 text-xs bg-white">
              <option value="viewer">Viewer</option>
              <option value="editor">Editor</option>
              <option value="owner">Owner</option>
            </select>
            <button @click="createInvitation" :disabled="busy || !inviteEmail.trim()" class="px-3 py-1.5 text-xs font-medium text-white bg-blue-600 rounded-md disabled:opacity-50">
              Create invitation
            </button>
          </div>
          <p class="text-[10px] text-gray-400 mt-2">
            If SMTP is not configured, copy the generated invitation link manually.
          </p>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = defineProps<{
  isOpen: boolean
  workspaces: any[]
  user: any
}>()

const emit = defineEmits(['close', 'created'])

const users = ref<any[]>([])
const organizations = ref<any[]>([])
const targetOrg = ref('')
const newOrgName = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const username = ref('')
const displayName = ref('')
const email = ref('')
const password = ref('')
const isAdmin = ref(false)
const inviteEmail = ref('')
const inviteWorkspace = ref('')
const inviteRole = ref('editor')

const availableWorkspaces = computed(() =>
  props.workspaces.filter(w => !targetOrg.value || w.org_id === targetOrg.value))

const readError = async (res: Response) => {
  try {
    const body = await res.json()
    return typeof body?.error?.detail === 'string'
      ? body.error.detail : `Request failed (${res.status})`
  } catch {
    return `Request failed (${res.status})`
  }
}

const loadUsers = async () => {
  loading.value = true
  try {
    const [userRes, orgRes] = await Promise.all([
      fetch('/api/admin/users'),
      fetch('/api/admin/organizations')
    ])
    if (!userRes.ok) throw new Error(await readError(userRes))
    if (!orgRes.ok) throw new Error(await readError(orgRes))
    users.value = await userRes.json()
    organizations.value = await orgRes.json()
    if (!targetOrg.value) targetOrg.value = props.user?.org_id || ''
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

const withBusy = async (action: () => Promise<void>) => {
  busy.value = true
  error.value = ''
  notice.value = ''
  try { await action() } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    busy.value = false
  }
}

const createUser = () => withBusy(async () => {
  const res = await fetch('/api/admin/users', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      username: username.value.trim(),
      display_name: displayName.value.trim(),
      email: email.value.trim() || null,
      password: password.value,
      is_admin: isAdmin.value,
      org_id: targetOrg.value || null
    })
  })
  if (!res.ok) throw new Error(await readError(res))
  username.value = ''
  displayName.value = ''
  email.value = ''
  password.value = ''
  isAdmin.value = false
  await loadUsers()
  emit('created')
})

const resetPassword = (user: any) => withBusy(async () => {
  const res = await fetch(`/api/admin/users/${user.id}/reset-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({})
  })
  if (!res.ok) throw new Error(await readError(res))
  const body = await res.json()
  notice.value = `Temporary password for ${user.username}: ${body.password}`
})

const resetMfa = (user: any) => withBusy(async () => {
  const res = await fetch(`/api/admin/users/${user.id}/reset-mfa`, {
    method: 'POST'
  })
  if (!res.ok) throw new Error(await readError(res))
  await loadUsers()
})

const toggleActive = (user: any) => withBusy(async () => {
  const res = await fetch(`/api/admin/users/${user.id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ is_active: !user.is_active })
  })
  if (!res.ok) throw new Error(await readError(res))
  await loadUsers()
})

const createInvitation = () => withBusy(async () => {
  const res = await fetch('/api/admin/invitations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email: inviteEmail.value.trim(),
      workspace_ids: inviteWorkspace.value ? [inviteWorkspace.value] : [],
      role: inviteRole.value
    })
  })
  if (!res.ok) throw new Error(await readError(res))
  const body = await res.json()
  notice.value = body.link
  inviteEmail.value = ''
})

const createOrganization = () => withBusy(async () => {
  const res = await fetch('/api/admin/organizations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: newOrgName.value.trim() })
  })
  if (!res.ok) throw new Error(await readError(res))
  const org = await res.json()
  newOrgName.value = ''
  targetOrg.value = org.org_id
  await loadUsers()
})

watch(() => props.isOpen, open => {
  if (open) {
    error.value = ''
    notice.value = ''
    loadUsers()
  }
})
</script>
