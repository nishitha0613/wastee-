import React from 'react';
import { Toast } from './ui';

export default function ToastNotice({ message, type = 'info', onClose }) {
  return <Toast message={message} type={type} onClose={onClose} />;
}
