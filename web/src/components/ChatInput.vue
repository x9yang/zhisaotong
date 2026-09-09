<template>
  <div class="chat-input">
    <div class="input-row">
      <label class="upload-btn" title="上传图片">
        📷
        <input type="file" accept="image/png,image/jpeg" @change="handleFile" :disabled="disabled || isStreaming" hidden />
      </label>
      <input
        v-model="message"
        type="text"
        placeholder="输入消息..."
        @keydown.enter.prevent="send"
        :disabled="disabled || isStreaming"
      />
      <button v-if="isStreaming" type="button" class="stop-btn" @click="emit('stop')">停止生成</button>
      <button v-else @click="send" :disabled="disabled || !message.trim()">发送</button>
    </div>
    <div v-if="imageName" class="file-info">
      📎 {{ imageName }}
      <button @click="clearFile" class="clear-btn">×</button>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'

const props = defineProps({
  disabled: Boolean,
  isStreaming: Boolean,
})

const emit = defineEmits(['send', 'stop'])

const message = ref('')
const imageBase64 = ref('')
const imageName = ref('')

function handleFile(e) {
  const file = e.target.files[0]
  if (!file) return
  imageName.value = file.name
  const reader = new FileReader()
  reader.onload = () => {
    imageBase64.value = reader.result.split(',')[1]
  }
  reader.readAsDataURL(file)
}

function clearFile() {
  imageBase64.value = ''
  imageName.value = ''
}

function send() {
  const text = message.value.trim()
  if (!text && !imageBase64.value) return
  emit('send', { message: text, imageBase64: imageBase64.value })
  message.value = ''
  clearFile()
}
</script>

<style scoped>
.chat-input {
  padding: 16px 24px;
  background: #fff;
  border-top: 1px solid #e8e8e8;
}

.input-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.upload-btn {
  cursor: pointer;
  font-size: 20px;
  padding: 6px;
  border-radius: 6px;
  transition: background 0.2s;
}

.upload-btn:hover {
  background: #f0f0f0;
}

input[type='text'] {
  flex: 1;
  padding: 10px 14px;
  border: 1px solid #ddd;
  border-radius: 8px;
  font-size: 14px;
  outline: none;
}

input[type='text']:focus {
  border-color: #667eea;
}

button {
  padding: 10px 20px;
  background: #667eea;
  color: #fff;
  border: none;
  border-radius: 8px;
  cursor: pointer;
  font-size: 14px;
}

button:hover {
  background: #5a6fd6;
}

button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.file-info {
  margin-top: 8px;
  font-size: 13px;
  color: #666;
  display: flex;
  align-items: center;
  gap: 4px;
}

.clear-btn {
  background: none;
  color: #999;
  padding: 0 4px;
  font-size: 16px;
}

.clear-btn:hover {
  color: #ff4d4f;
}
</style>
