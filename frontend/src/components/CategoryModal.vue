<template>
  <div v-if="isOpen" class="fixed inset-0 bg-black/40 flex items-center justify-center z-[110]">
    <div class="bg-white rounded-xl shadow-xl w-[380px]">
      <div class="px-5 py-4 border-b border-gray-100 flex justify-between items-center">
        <h3 class="text-base font-semibold text-gray-800">{{ category ? 'Rename category' : 'New category' }}</h3>
        <button @click="$emit('close')" class="text-gray-400 hover:text-gray-600 text-xl leading-none">×</button>
      </div>
      <form @submit.prevent="submit" class="p-5 flex flex-col gap-3">
        <label class="text-xs font-medium text-gray-700">Category name</label>
        <input
          ref="inputRef"
          v-model="name"
          maxlength="80"
          placeholder="e.g. Flooring, Furniture, Kitchen"
          class="w-full px-3 py-2 border rounded-md text-sm focus:ring-blue-500"
        />
        <p v-if="error" class="text-xs text-red-500">{{ error }}</p>
        <div class="flex justify-between items-center pt-2">
          <button
            v-if="category"
            type="button"
            @click="$emit('delete', category)"
            class="text-xs text-red-500 hover:text-red-700"
          >Delete category</button>
          <span v-else />
          <div class="flex gap-2">
            <button type="button" @click="$emit('close')" class="px-3 py-1.5 text-xs border rounded-md bg-white hover:bg-gray-50">Cancel</button>
            <button type="submit" :disabled="!name.trim()" class="px-3 py-1.5 text-xs text-white bg-blue-600 rounded-md disabled:opacity-50">Save</button>
          </div>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'

const props = defineProps<{
  isOpen: boolean
  category: any | null
}>()
const emit = defineEmits(['close', 'save', 'delete'])

const name = ref('')
const error = ref('')
const inputRef = ref<HTMLInputElement | null>(null)

watch(() => props.isOpen, async open => {
  if (!open) return
  name.value = props.category?.name || ''
  error.value = ''
  await nextTick()
  inputRef.value?.focus()
})

const submit = () => {
  const value = name.value.trim()
  if (!value) {
    error.value = 'Name is required.'
    return
  }
  emit('save', value)
}
</script>
