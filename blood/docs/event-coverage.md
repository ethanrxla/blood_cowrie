# Blood event coverage

Based on src/cowrie/core/eventids.py. Done means an emitter exists, without implying full upstream field or trigger parity. Visible read and interactive filter input carries a realm. BusyBox emits command.success for a resolved applet, PHP for input, and passwd on successful simulated changes. Password dialogue text is excluded. command.chpasswd reports up to 64 valid targets per dispatch. Unknown commands emit command.failed even when another command in the list succeeds. Invalid input also emits command.failed. Ordinary nonzero statuses no longer do. Download events include the requested URL and, on success, the quarantine path, size and SHA-256. Refused forwarding stops at the request event.

| Event ID | Status |
| --- | --- |
| cowrie.abuseipdb.ratelimited | N/A — optional abuseipdb plugin |
| cowrie.abuseipdb.reportedip | N/A — optional abuseipdb plugin |
| cowrie.abuseipdb.reportfail | N/A — optional abuseipdb plugin |
| cowrie.abuseipdb.started | N/A — optional abuseipdb plugin |
| cowrie.abuseipdb.wakeup | N/A — optional abuseipdb plugin |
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
| cowrie.direct-tcpip.data | N/A — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.ja4 | N/A — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.ja4h | N/A — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.redirect | N/A — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.direct-tcpip.request | Done |
| cowrie.direct-tcpip.tunnel | N/A — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.tunnelproxy-tcpip.data | N/A — forwarding, tunneling and traffic fingerprinting are disabled |
| cowrie.greynoise.result | N/A — optional greynoise plugin |
| cowrie.malwarebazaar.submitted | N/A — optional malwarebazaar plugin |
| cowrie.log.closed | Done |
| cowrie.log.open | Done |
| cowrie.login.failed | Done |
| cowrie.login.success | Done |
| cowrie.otx.submitted | N/A — optional otx plugin |
| cowrie.proxy.backend_connect_error | N/A — optional backend proxy |
| cowrie.proxy.backend_connected | N/A — optional backend proxy |
| cowrie.proxy.backend_disconnected | N/A — optional backend proxy |
| cowrie.proxy.client_disconnect | N/A — optional backend proxy |
| cowrie.proxy.ssh | N/A — optional backend proxy |
| cowrie.reversedns.connect | N/A — optional reversedns plugin |
| cowrie.reversedns.forward | N/A — optional reversedns plugin |
| cowrie.session.closed | Done |
| cowrie.session.connect | Done |
| cowrie.session.file_download | Done |
| cowrie.session.file_download.failed | Done |
| cowrie.session.file_upload | Done |
| cowrie.session.input | Done |
| cowrie.session.params | Done |
| cowrie.telnet.error | Done |
| cowrie.telnet.exploit_attempt | Done — bounded NEW-ENVIRON detection |
| cowrie.telnet.exploit_success | N/A — optional vulnerable-login emulation is disabled. Environment values never authorize a login. |
| cowrie.telnet.option | Done |
| cowrie.urlhaus.submitted | N/A — optional urlhaus plugin |
| cowrie.virustotal.scanfile | N/A — optional virustotal plugin |
| cowrie.virustotal.scanurl | N/A — optional virustotal plugin |
