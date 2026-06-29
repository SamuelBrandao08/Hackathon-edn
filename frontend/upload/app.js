const MAX_FILE_SIZE_MB = 20
const MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

// URL da API integrada da lógica anterior
// Exemplo: 'https://<id>.execute-api.us-east-2.amazonaws.com/prod'
const API_URL = '<YOUR_API_GATEWAY_URL_HERE>'

const form = document.querySelector('#uploadForm')
const cpfInput = document.querySelector('#clientCpf')
const dropZone = document.querySelector('#dropZone')
const fileInput = document.querySelector('#documents')
const fileList = document.querySelector('#fileList')
const statusMessage = document.querySelector('#statusMessage')
const submitButton = document.querySelector('#submitButton')
const resultBox = document.querySelector('#resultBox')
const submissionNumber = document.querySelector('#submissionNumber')

let selectedFiles = []

function onlyDigits(value) {
  return value.replace(/\D/g, '')
}

function maskCpf(value) {
  const digits = onlyDigits(value).slice(0, 11)
  return digits
    .replace(/(\d{3})(\d)/, '$1.$2')
    .replace(/(\d{3})(\d)/, '$1.$2')
    .replace(/(\d{3})(\d{1,2})$/, '$1-$2')
}

function isValidCpf(cpf) {
  const digits = onlyDigits(cpf)
  if (digits.length !== 11 || /^(\d)\1{10}$/.test(digits)) return false

  // Validação simples de CPF (Apenas para consistência da UI original)
  let sum = 0
  for (let i = 0; i < 9; i++) sum += parseInt(digits.charAt(i)) * (10 - i)
  let rev = 11 - (sum % 11)
  if (rev === 10 || rev === 11) rev = 0
  if (rev !== parseInt(digits.charAt(9))) return false

  sum = 0
  for (let i = 0; i < 10; i++) sum += parseInt(digits.charAt(i)) * (11 - i)
  rev = 11 - (sum % 11)
  if (rev === 10 || rev === 11) rev = 0
  if (rev !== parseInt(digits.charAt(10))) return false

  return true
}

function formatBytes(bytes) {
  if (bytes === 0) return '0 Bytes'
  const k = 1024
  const sizes = ['Bytes', 'KB', 'MB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
}

function setStatus(text, type = '') {
  statusMessage.textContent = text
  statusMessage.className = 'status'
  if (type) statusMessage.classList.add(type)
}

function resetResult() {
  resultBox.hidden = true
  submissionNumber.textContent = ''
}

function renderFileList() {
  fileList.innerHTML = ''

  selectedFiles.forEach((file, index) => {
    const li = document.createElement('li')
    li.className = 'file-item'

    const info = document.createElement('div')
    info.className = 'file-info'

    const name = document.createElement('p')
    name.className = 'file-name'
    name.textContent = file.name

    const meta = document.createElement('span')
    meta.className = 'file-meta'
    meta.textContent = formatBytes(file.size)

    info.appendChild(name)
    info.appendChild(meta)

    const removeBtn = document.createElement('button')
    removeBtn.type = 'button'
    removeBtn.className = 'remove-file-button'
    removeBtn.setAttribute('aria-label', `Remover arquivo ${file.name}`)
    removeBtn.innerHTML = '&times;'
    removeBtn.addEventListener('click', () => {
      selectedFiles.splice(index, 1)
      renderFileList()
    })

    li.appendChild(info)
    li.appendChild(removeBtn)
    fileList.appendChild(li)
  })
}

function handleFiles(files) {
  resetResult()
  const fileArray = Array.from(files)

  for (const file of fileArray) {
    if (file.size > MAX_FILE_SIZE_BYTES) {
      setStatus(
        `O arquivo "${file.name}" excede o limite de ${MAX_FILE_SIZE_MB} MB.`,
        'error'
      )
      return
    }

    // Verificação de duplicata simples
    if (
      !selectedFiles.some(f => f.name === file.name && f.size === file.size)
    ) {
      selectedFiles.push(file)
    }
  }

  renderFileList()
  setStatus('')
}

// Conversor Base64 da lógica anterior
function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result.split(',')[1])
    reader.onerror = reject
    reader.readAsDataURL(file)
  })
}

// Event Listeners da UI
cpfInput.addEventListener('input', e => {
  e.target.value = maskCpf(e.target.value)
})

dropZone.addEventListener('click', () => fileInput.click())
dropZone.addEventListener('keydown', e => {
  if (e.key === ' ' || e.key === 'Enter') {
    e.preventDefault()
    fileInput.click()
  }
})

fileInput.addEventListener('change', e => handleFiles(e.target.files))
;['dragenter', 'dragover'].forEach(eventName => {
  dropZone.addEventListener(eventName, event => {
    event.preventDefault()
    dropZone.classList.add('is-dragging')
  })
})
;['dragleave', 'drop'].forEach(eventName => {
  dropZone.addEventListener(eventName, event => {
    event.preventDefault()
    dropZone.classList.remove('is-dragging')
  })
})

dropZone.addEventListener('drop', event =>
  handleFiles(event.dataTransfer.files)
)

// Processamento do formulário com envio em lote via JSON/Base64
form.addEventListener('submit', async event => {
  event.preventDefault()
  resetResult()

  const cpf = cpfInput.value.trim()

  if (!isValidCpf(cpf)) {
    setStatus('Informe um CPF válido para identificar o cliente.', 'error')
    cpfInput.focus()
    return
  }

  if (selectedFiles.length === 0) {
    setStatus('Selecione pelo menos um documento para envio.', 'error')
    return
  }

  submitButton.disabled = true
  setStatus('Convertendo e enviando documentos...', '')

  try {
    // Transforma a lista de arquivos atual em objetos de documento mapeados com Base64
    const documents = await Promise.all(
      selectedFiles.map(async file => ({
        filename: file.name,
        content_base64: await fileToBase64(file),
        content_type: file.type || 'application/octet-stream'
      }))
    )

    // Envio para o endpoint em lote da URL fornecida
    const response = await fetch(`${API_URL}/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sinistro_id: undefined, // Pode ser mapeado dinamicamente se necessário
        cpf_cliente: onlyDigits(cpf), // Passando metadado útil do CPF junto ao payload
        documents
      })
    })

    if (!response.ok) {
      throw new Error('Falha na resposta do servidor')
    }

    const resultado = await response.json()

    // Mostra o resultado na tela
    submissionNumber.textContent =
      resultado.sinistro_id || JSON.stringify(resultado)
    resultBox.hidden = false
    setStatus('Envio concluído com sucesso!', 'success')

    // Limpa o formulário e estado
    form.reset()
    selectedFiles = []
    renderFileList()
  } catch (error) {
    setStatus('Erro ao processar ou enviar os documentos para a API.', 'error')
    console.error(error)
  } finally {
    submitButton.disabled = false
  }
})
