import '/node_modules/frappe-gantt/dist/frappe-gantt.css'
import { createApp, h } from 'vue'
import { RouterView } from 'vue-router'
import './style.css'
import './api'
import router from './router'

const Root = {
  render: () => h(RouterView)
}

createApp(Root).use(router).mount('#app')
