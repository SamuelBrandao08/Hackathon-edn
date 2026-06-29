// ⚠️ Configure com a URL do seu API Gateway após o deploy
      // Exemplo: https://<id>.execute-api.us-east-2.amazonaws.com/agent/query
      const API_URL = 'YOUR_API_GATEWAY_URL_HERE'

      let sessionId = ''

      const chatContainer = document.getElementById('chat-container')
      const chatForm = document.getElementById('chat-form')
      const queryInput = document.getElementById('query-input')
      const sinistroInput = document.getElementById('sinistro-id')
      const sessionBadge = document.getElementById('session-badge')
      const typingIndicator = document.getElementById('typing-indicator')

      function appendMessage(sender, text, isUser = false) {
        const msgDiv = document.createElement('div')
        msgDiv.className = `flex items-start space-x-3 ${isUser ? 'justify-end' : ''}`
        const avatarHtml = isUser
          ? `<div class="bg-slate-200 text-slate-700 p-2 rounded-lg text-sm font-bold order-2 ml-3">Você</div>`
          : `<div class="bg-blue-100 text-blue-600 p-2 rounded-lg text-sm font-bold">Atlas</div>`
        const contentHtml = `
          <div class="${isUser ? 'bg-blue-600 text-white' : 'bg-white border border-slate-200 text-slate-800'} p-3 rounded-lg max-w-[80%] shadow-sm whitespace-pre-line text-sm">
            ${text}
          </div>`
        msgDiv.innerHTML = isUser ? contentHtml + avatarHtml : avatarHtml + contentHtml
        chatContainer.appendChild(msgDiv)
        chatContainer.scrollTop = chatContainer.scrollHeight
      }

      chatForm.addEventListener('submit', async e => {
        e.preventDefault()
        const query = queryInput.value.trim()
        const sinistroId = sinistroInput.value.trim()
        if (!query) return

        appendMessage('Você', query, true)
        queryInput.value = ''
        typingIndicator.classList.remove('hidden')

        const payload = { query }
        if (sessionId) payload.session_id = sessionId
        if (sinistroId) payload.sinistro_id = sinistroId

        try {
          const response = await fetch(API_URL, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          })
          if (!response.ok) throw new Error('Erro na comunicação com o servidor.')
          const data = await response.json()
          if (data.session_id) {
            sessionId = data.session_id
            sessionBadge.textContent = `Sessão: ${sessionId}`
          }
          appendMessage('Atlas', data.answer)
        } catch (error) {
          console.error(error)
          appendMessage('Atlas', '❌ Desculpe, ocorreu um erro ao processar sua requisição. Tente novamente mais tarde.')
        } finally {
          typingIndicator.classList.add('hidden')
        }
      })