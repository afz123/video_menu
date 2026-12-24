import React, { useState, useRef } from 'react';
import { notify } from './ui';
import { UploadCloud, CheckCircle2, Loader2 } from 'lucide-react';
import { menuService } from '../../services/menuService';

export const VideoDropzone = ({ onMediaReady, currentMediaId }) => {
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [mediaId, setMediaId] = useState(currentMediaId || null);
  const [isProcessing, setIsProcessing] = useState(false);
  const fileInputRef = useRef(null);

  const handleFiles = async (file) => {
    if (!file) return;

    // Check media type (videos and photos)
    const validVideoExts = ['mp4', 'mov', 'webm', 'mkv', 'avi'];
    const validImageExts = ['jpg', 'jpeg', 'png', 'webp', 'heic'];
    const validExtensions = [...validVideoExts, ...validImageExts];
    const ext = file.name.split('.').pop().toLowerCase();
    if (!validExtensions.includes(ext)) {
      notify(`Формат .${ext} не поддерживается. Допустимы видео (${validVideoExts.join(', ')}) и фото (${validImageExts.join(', ')})`);
      return;
    }

    const isImage = file.type.startsWith('image/') || validImageExts.includes(ext);
    setSelectedFile(file);
    const localUrl = URL.createObjectURL(file);
    setPreviewUrl({ url: localUrl, isImage });

    // Auto upload to backend
    setIsUploading(true);
    setStatusMessage(isImage ? 'Загрузка фото на сервер...' : 'Загрузка видео на сервер...');

    try {
      const res = await menuService.uploadVideo(file);
      setMediaId(res.media_id);
      setIsUploading(false);
      setIsProcessing(true);
      setStatusMessage(isImage ? 'FFmpeg оптимизирует фото (LQIP + HD WebP)...' : 'FFmpeg обрабатывает видео (генерация LQIP и 720p H.264)...');

      if (onMediaReady) onMediaReady(res.media_id);

      // Poll status up to 90 seconds (60 attempts x 1.5s)
      let attempts = 0;
      const pollInterval = setInterval(async () => {
        attempts++;
        try {
          const statusRes = await menuService.getMediaStatus(res.media_id);
          if (statusRes.status === 'READY') {
            setIsProcessing(false);
            setStatusMessage(isImage ? 'Фото успешно оптимизировано и готово!' : 'Видео успешно оптимизировано и готово!');
            clearInterval(pollInterval);
          } else if (statusRes.status === 'FAILED') {
            setIsProcessing(false);
            setStatusMessage('Ошибка обработки: ' + (statusRes.error_message || 'Неизвестно'));
            clearInterval(pollInterval);
          }
        } catch (_) {}

        if (attempts > 60) {
          clearInterval(pollInterval);
          setIsProcessing(false);
          setStatusMessage('Обработка продолжается в фоне.');
        }
      }, 1500);

    } catch (err) {
      setIsUploading(false);
      setIsProcessing(false);
      setStatusMessage('Ошибка загрузки: ' + err.message);
    }
  };

  const onDragOver = (e) => {
    e.preventDefault();
    setDragActive(true);
  };

  const onDragLeave = () => {
    setDragActive(false);
  };

  const onDrop = (e) => {
    e.preventDefault();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFiles(e.dataTransfer.files[0]);
    }
  };

  return (
    <div style={{ width: '100%' }}>
      <input
        ref={fileInputRef}
        type="file"
        accept="video/mp4,video/quicktime,video/webm,video/x-matroska,video/avi,image/jpeg,image/png,image/webp,image/heic"
        style={{ display: 'none' }}
        onChange={(e) => {
          if (e.target.files && e.target.files[0]) {
            handleFiles(e.target.files[0]);
          }
        }}
      />

      <div
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
        onClick={() => fileInputRef.current?.click()}
        style={{
          border: `1px dashed ${dragActive ? 'var(--accent-gold)' : 'var(--line-strong)'}`,
          backgroundColor: dragActive ? 'var(--accent-soft)' : 'var(--field)',
          borderRadius: '8px',
          padding: '24px',
          textAlign: 'center',
          cursor: 'pointer',
          transition: 'background-color .15s, border-color .15s, color .15s',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: '12px',
          minHeight: '180px'
        }}
      >
        {previewUrl ? (
          <div style={{ position: 'relative', width: '120px', height: '160px', borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--line)' }}>
            {previewUrl.isImage ? (
              <img
                src={previewUrl.url}
                alt="Preview"
                style={{ width: '100%', height: '100%', objectFit: 'cover' }}
              />
            ) : (
              <video
                src={previewUrl.url}
                autoPlay
                loop
                muted
                playsInline
                style={{ width: '100%', height: '100%', objectFit: 'cover' }}
              />
            )}
          </div>
        ) : (
          <UploadCloud size={24} strokeWidth={1.5} color="var(--text-muted)" />
        )}

        <div>
          <div style={{ fontSize: '14px', fontWeight: '500', color: 'var(--text-main)', marginBottom: '4px' }}>
            {selectedFile ? selectedFile.name : 'Выберите видео или фото, можно перетащить сюда'}
          </div>
          <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
            Лучше вертикальное, 9:16. MP4, MOV, WebM, JPG, PNG, WebP
          </div>
        </div>

        {/* Status indicators */}
        {isUploading && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--accent-gold)', fontSize: '13px' }}>
            <Loader2 size={16} className="animate-spin" />
            <span>{statusMessage}</span>
          </div>
        )}

        {isProcessing && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--warn)', fontSize: '13px' }}>
            <Loader2 size={16} className="animate-spin" />
            <span>{statusMessage}</span>
          </div>
        )}

        {!isUploading && !isProcessing && mediaId && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--good)', fontSize: '13px' }}>
            <CheckCircle2 size={16} />
            <span>{statusMessage || 'Видео привязано (ID: ' + mediaId + ')'}</span>
          </div>
        )}
      </div>
    </div>
  );
};
