"""Expose only OpenSSH public material from keys actually loaded by the bridge."""
from pathlib import Path
import sys
from cloud import replace

bridge = Path(sys.argv[1])
replace(bridge, "struct Engine {", "struct Engine {\n    public_keys: String,")
replace(bridge, '            .env("COWRIE_SHELL_USER", user)', '''            .env("COWRIE_PUBLIC_KEYS", &self.public_keys)
            .env("COWRIE_SHELL_USER", user)''')
replace(bridge, '        cap: 0,', '        public_keys: String::new(),\n        cap: 0,')
replace(bridge, "    let config = Arc::new(config);", r'''    let mut public_keys = String::new();
    for key in &config.keys {
        let public = key.public_key().to_openssh()?;
        let mut fields = public.split_whitespace();
        if let (Some(kind), Some(encoded)) = (fields.next(), fields.next()) {
            public_keys.push_str(&format!("{kind} {encoded}\n"));
        }
    }
    let config = Arc::new(config);''')
replace(bridge, "            ..(*engine).clone()", "            public_keys: public_keys.clone(),\n            ..(*engine).clone()")
