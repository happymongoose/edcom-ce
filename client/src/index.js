import './utils/browser-date-locale';
import React from 'react';
import ReactDOM from 'react-dom';
import { BrowserRouter as Router } from "react-router-dom";
import './assets/bootstrap/bootstrap.min.css';
import 'font-awesome/css/font-awesome.css';
import './index.css';
import App from './App';
//import registerServiceWorker from './registerServiceWorker';

// Identify this compiled release without changing the visible interface.
// CSS-only releases must also have distinct JavaScript and source-map names.
document.documentElement.setAttribute('data-edcom-build', process.env.REACT_APP_EDCOM_BUILD || 'development');

ReactDOM.render(
  <Router>
    <App />
  </Router>,
  document.getElementById('root')
);
//registerServiceWorker();
