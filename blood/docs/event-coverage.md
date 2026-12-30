# Blood event coverage

Based on src/cowrie/core/eventids.py. Done means an emitter exists, without implying full upstream field or trigger parity. Visible read and interactive filter input carries a realm. BusyBox emits command.success for a resolved applet, PHP for input, and passwd on successful simulated changes. Password dialogue text is excluded. command.chpasswd reports up to 64 valid targets per dispatch. Unknown commands emit command.failed even when another command in the list succeeds. Invalid input also emits command.failed. Ordinary nonzero statuses no longer do. Download events include the requested URL and, on success, the quarantine path, size and SHA-256. Refused forwarding stops at the request event.

| Event ID | Status |
| --- | --- |
| cowrie.abuseipdb.ratelimited | Optional add-on, left out — abuseipdb plugin |
| cowrie.abuseipdb.reportedip | Optional add-on, left out — abuseipdb plugin |
| cowrie.abuseipdb.reportfail | Optional add-on, left out — abuseipdb plugin |
| cowrie.abuseipdb.started | Optional add-on, left out — abuseipdb plugin |
| cowrie.abuseipdb.wakeup | Optional add-on, left out — abuseipdb plugin |
| cowrie.client.fingerprint | Done |
| cowrie.client.kex | Done |
| cowrie.client.kex_unexpected | Done |
| cowrie.client.malformed_packet | Done |
| cowrie.client.size | Done |
| cowrie.client.var | Done |
| cowrie.client.version | Done |
| cowrie.command.chpasswd | Done |
| cowrie.command.failed | Done |
| cowrie.command.input | Done |
| cowrie.command.success | Done |
| cowrie.direct-tcpip.data | Not applicable — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.ja4 | Not applicable — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.ja4h | Not applicable — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.redirect | Not applicable — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.request | Done |
| cowrie.direct-tcpip.tunnel | Not applicable — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.tunnelproxy-tcpip.data | Not applicable — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.greynoise.result | Optional add-on, left out — greynoise plugin |
| cowrie.malwarebazaar.submitted | Optional add-on, left out — malwarebazaar plugin |
| cowrie.log.closed | Done |
| cowrie.log.open | Done |
| cowrie.login.failed | Done |
| cowrie.login.success | Done |
| cowrie.otx.submitted | Optional add-on, left out — otx plugin |
| cowrie.proxy.backend_connect_error | Optional add-on, left out — backend proxy |
| cowrie.proxy.backend_connected | Optional add-on, left out — backend proxy |
| cowrie.proxy.backend_disconnected | Optional add-on, left out — backend proxy |
| cowrie.proxy.client_disconnect | Optional add-on, left out — backend proxy |
| cowrie.proxy.ssh | Optional add-on, left out — backend proxy |
| cowrie.reversedns.connect | Optional add-on, left out — reversedns plugin |
| cowrie.reversedns.forward | Optional add-on, left out — reversedns plugin |
| cowrie.session.closed | Done |
| cowrie.session.connect | Done |
| cowrie.session.file_download | Done |
| cowrie.session.file_download.failed | Done |
| cowrie.session.file_upload | Done |
| cowrie.session.input | Done |
| cowrie.session.params | Done |
| cowrie.telnet.error | Done |
| cowrie.telnet.exploit_attempt | Done — bounded NEW-ENVIRON detection |
| cowrie.telnet.exploit_success | Not applicable — vulnerable-login emulation is disabled. Environment values never authorize a login. |
| cowrie.telnet.option | Done |
| cowrie.urlhaus.submitted | Optional add-on, left out — urlhaus plugin |
| cowrie.virustotal.scanfile | Optional add-on, left out — virustotal plugin |
| cowrie.virustotal.scanurl | Optional add-on, left out — virustotal plugin |
