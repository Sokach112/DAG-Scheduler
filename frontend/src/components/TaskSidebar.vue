<template>
  <aside class="w-[35%] min-w-[360px] max-w-[500px] bg-white border-r border-gray-200 flex flex-col shadow-sm">
    <div class="flex items-center justify-between px-4 py-3 border-b border-gray-100 bg-gray-50/50">
      <div class="flex items-center gap-3">
        <input type="checkbox" :checked="isAllSelected" @change="toggleSelectAll" class="rounded text-blue-600 w-4 h-4 cursor-pointer" />
        <h2 class="text-sm font-medium text-gray-700 flex items-center gap-2">
          <ListTodo class="w-4 h-4 text-gray-400" /> Task List ({{ tasks.length }})
        </h2>
      </div>

      <div class="flex gap-2 items-center shrink-0">
        <button v-if="selectedEids.length > 0" @click="batchDelete" class="flex items-center gap-1 bg-red-50 text-red-600 border border-red-200 px-2 py-1.5 rounded text-sm">
          <Trash2 class="w-4 h-4" /> Delete ({{ selectedEids.length }})
        </button>

        <input type="file" ref="fileInput" @change="importJson" accept=".json" class="hidden" />
        <button @click="fileInput?.click()" class="p-1.5 border rounded hover:bg-gray-50 text-gray-600" title="Import JSON">
          <Upload class="w-4 h-4" />
        </button>
        <button @click="exportJson" class="p-1.5 border rounded hover:bg-gray-50 text-gray-600" title="Export JSON">
          <Download class="w-4 h-4" />
        </button>
        <button @click="$emit('new-category')" class="p-1.5 border rounded hover:bg-gray-50 text-gray-600" title="New category">
          <FolderPlus class="w-4 h-4" />
        </button>

        <button @click="$emit('open-new', null)" class="flex items-center gap-1 px-3 py-1.5 border border-gray-300 rounded text-sm font-medium hover:bg-gray-50 text-gray-700 whitespace-nowrap shrink-0">
          <Plus class="w-4 h-4" /> New
        </button>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto p-4 bg-[#fafafa] flex flex-col gap-3">
      <template v-for="group in groups" :key="group.id || '__uncategorized'">
        <section
          v-if="categories.length"
          class="flex flex-col gap-1.5"
          @dragover.prevent
          @drop="dropOnCategory(group.id)"
        >
          <div class="flex items-center justify-between px-1 group">
            <button @click="toggleGroup(group.id)" class="flex items-center gap-1.5 min-w-0 text-left">
              <ChevronDown v-if="!isCollapsed(group.id)" class="w-3.5 h-3.5 text-gray-400 shrink-0" />
              <ChevronRight v-else class="w-3.5 h-3.5 text-gray-400 shrink-0" />
              <Folder class="w-3.5 h-3.5 text-blue-500 shrink-0" />
              <span class="text-xs font-semibold text-gray-600 truncate">{{ group.name }}</span>
              <span class="text-[10px] text-gray-400">{{ group.tasks.length }}</span>
            </button>
            <div class="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
              <button @click="$emit('open-new', group.id)" class="p-1 text-gray-400 hover:text-blue-600" title="Add task to category">
                <Plus class="w-3.5 h-3.5" />
              </button>
              <button v-if="group.id" @click="$emit('edit-category', group.category)" class="p-1 text-gray-400 hover:text-blue-600" title="Rename category">
                <Pencil class="w-3.5 h-3.5" />
              </button>
              <button v-if="group.id" @click="$emit('delete-category', group.category)" class="p-1 text-gray-400 hover:text-red-500" title="Delete category">
                <Trash2 class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div v-show="!isCollapsed(group.id)" class="flex flex-col gap-2">
            <div
              v-for="task in group.tasks"
              :key="task.eid"
              draggable="true"
              @dragstart="dragEid = task.eid"
              @dragend="dragEid = null"
              @click="$emit('edit', task)"
              class="bg-white p-3 border rounded-lg shadow-sm hover:border-blue-400 cursor-pointer flex items-start gap-3"
              :class="selectedEids.includes(task.eid) ? 'border-blue-400 bg-blue-50/30' : 'border-gray-200'"
            >
              <div @click.stop class="pt-0.5">
                <input type="checkbox" :value="task.eid" :checked="selectedEids.includes(task.eid)" @change="toggleSelect(task.eid)" class="rounded text-blue-600 w-4 h-4" />
              </div>
              <div class="flex-1 min-w-0">
                <div class="flex items-center gap-2">
                  <span class="font-semibold text-gray-800 text-sm truncate">{{ task.description }}</span>
                  <span class="text-gray-500 text-xs shrink-0">{{ task.eid }}</span>
                </div>
                <div class="text-xs text-gray-400 mt-1 font-mono truncate">{{ task.start.substring(0, 16).replace('T', ' ') }} ~ {{ task.deadline.substring(0, 16).replace('T', ' ') }}</div>
              </div>
            </div>
            <p v-if="!group.tasks.length" class="text-[11px] text-gray-400 italic px-3 py-2 border border-dashed rounded-lg">
              Drop tasks here or add one.
            </p>
          </div>
        </section>

        <!-- No categories yet: preserve the original flat task list. -->
        <template v-else>
          <div
            v-for="task in group.tasks"
            :key="task.eid"
            @click="$emit('edit', task)"
            class="bg-white p-3 border rounded-lg shadow-sm hover:border-blue-400 cursor-pointer flex items-start gap-3"
            :class="selectedEids.includes(task.eid) ? 'border-blue-400 bg-blue-50/30' : 'border-gray-200'"
          >
            <div @click.stop class="pt-0.5">
              <input type="checkbox" :value="task.eid" :checked="selectedEids.includes(task.eid)" @change="toggleSelect(task.eid)" class="rounded text-blue-600 w-4 h-4" />
            </div>
            <div class="flex-1 min-w-0">
              <div class="flex items-center gap-2">
                <span class="font-semibold text-gray-800 text-sm truncate">{{ task.description }}</span>
                <span class="text-gray-500 text-xs shrink-0">{{ task.eid }}</span>
              </div>
              <div class="text-xs text-gray-400 mt-1 font-mono truncate">{{ task.start.substring(0, 16).replace('T', ' ') }} ~ {{ task.deadline.substring(0, 16).replace('T', ' ') }}</div>
            </div>
          </div>
        </template>
      </template>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { ref, computed, reactive } from 'vue'
import {
  ChevronDown, ChevronRight, Download, Folder, FolderPlus, ListTodo, Pencil,
  Plus, Trash2, Upload
} from 'lucide-vue-next'

const props = defineProps<{
  tasks: any[]
  categories: any[]
}>()
const emit = defineEmits([
  'edit', 'open-new', 'update:tasks', 'new-category', 'edit-category',
  'delete-category', 'move-task'
])

const fileInput = ref<HTMLInputElement | null>(null)
const selectedEids = ref<string[]>([])
const collapsed = reactive<Record<string, boolean>>({})
const dragEid = ref<string | null>(null)

const groups = computed(() => {
  const categories = props.categories || []
  if (!categories.length) {
    return [{ id: null, name: 'Tasks', category: null, tasks: props.tasks }]
  }
  const result = categories.map((category: any) => ({
    id: category.id,
    name: category.name,
    category,
    tasks: props.tasks.filter(task => task.category_id === category.id)
  }))
  const uncategorized = props.tasks.filter(task =>
    !task.category_id || !categories.some((category: any) => category.id === task.category_id))
  if (uncategorized.length) {
    result.push({
      id: null, name: 'Uncategorized', category: null, tasks: uncategorized
    })
  }
  return result
})

const isAllSelected = computed(() =>
  props.tasks.length > 0 && selectedEids.value.length === props.tasks.length)

const toggleSelectAll = () => {
  selectedEids.value = isAllSelected.value ? [] : props.tasks.map(t => t.eid)
}
const toggleSelect = (eid: string) => {
  const idx = selectedEids.value.indexOf(eid)
  idx > -1 ? selectedEids.value.splice(idx, 1) : selectedEids.value.push(eid)
}
const toggleGroup = (id: string | null) => {
  const key = id || '__uncategorized'
  collapsed[key] = !collapsed[key]
}
const isCollapsed = (id: string | null) => Boolean(collapsed[id || '__uncategorized'])

const dropOnCategory = (categoryId: string | null) => {
  if (!dragEid.value) return
  emit('move-task', { eid: dragEid.value, categoryId })
  dragEid.value = null
}

const batchDelete = () => {
  if (!confirm(`Delete ${selectedEids.value.length} tasks?`)) return
  emit('update:tasks', props.tasks.filter(t => !selectedEids.value.includes(t.eid)))
  selectedEids.value = []
}

const exportJson = () => {
  const dataStr = "data:text/json;charset=utf-8," + encodeURIComponent(JSON.stringify({ version: 1, events: props.tasks }, null, 2))
  const a = document.createElement('a')
  a.href = dataStr
  a.download = `plan-${new Date().toISOString().slice(0, 10)}.json`
  a.click()
}
const importJson = (e: Event) => {
  const file = (e.target as HTMLInputElement).files?.[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = (ev) => {
    try {
      const data = JSON.parse(ev.target?.result as string)
      if (data.events) emit('update:tasks', data.events)
    } catch {
      alert('Invalid JSON')
    }
  }
  reader.readAsText(file)
}
</script>
