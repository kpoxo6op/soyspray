export const scenes = {
  'bit-rule': {
    title: 'What happens to one bit?',
    start: 'Suppose the browser and server already share a one-byte key.',
    end: 'A mask bit of 0 means keep the bit. A 1 means flip it. This rule is called XOR.'
  },
  'encrypt-a': {
    title: 'How does the browser encrypt A?',
    start: 'A is written as 01000001. Line up our key, 10110110, underneath it.',
    end: 'XOR produces 11110111. Its short hexadecimal form is F7.'
  },
  'wire-byte': {
    title: 'What crosses the network?',
    start: 'Both sides already have B6. The browser sends the result of its calculation.',
    end: 'The observer saw F7 in place of the letter. The mask B6 stayed on the devices.'
  },
  'decrypt-a': {
    title: 'How does the server recover A?',
    start: 'The server lines up the same mask under F7, the byte it received.',
    end: 'XOR with the same mask gives 01000001. That’s the original A.'
  },
  'aes-mask': {
    title: 'Where does HTTPS get the mask?',
    start:
      'We picked B6 by hand. An HTTPS connection using AES-GCM derives the mask from a key and a counter.',
    end: 'The page shows the mask byte from its AES-GCM experiment. XOR with it gives the ciphertext byte.'
  },
  byte: {
    title: 'What does the browser send?',
    start: 'You typed the letter A.',
    end: 'In memory, A is eight bits long. Its value is 65.'
  },
  clear: {
    title: 'Who else can read the letter?',
    start: 'First, send it without encryption.',
    end: 'Anyone listening sees the same A as the server. Let’s change the bits of A in a way the server can undo.'
  },
  'key-bytes': {
    title: 'Who shares our secret?',
    start:
      'We know how to encrypt A. How can we tell that we share a secret with the site we meant to visit?',
    end: 'The site proves its identity with a signature. It has a separate key for signing, also stored as bytes.'
  },
  'site-key': {
    title: 'Why does the site need two keys?',
    start: 'The site creates a matching pair of RSA keys.',
    end: 'The site uses one key to sign. Anyone can use the other to check the signature.'
  },
  'public-copy': {
    title: 'Which key can the site share?',
    start: 'The site has two related keys.',
    end: 'The certificate carries a copy of the public key. The private key stays with the site.'
  },
  fingerprint: {
    title: 'How can we tell the record changed?',
    start: 'A hash function takes all the bytes in the record and produces a fingerprint.',
    end: 'Change one digit and the fingerprint changes. Each side can calculate it independently.'
  },
  'make-mark': {
    title: 'What does the private key do?',
    start: 'The site has a record of the conversation and its private key.',
    end: 'It uses both to create a signature. The signature can travel separately.'
  },
  'check-mark': {
    title: 'Why does the browser need the public key?',
    start: 'The browser received a signature and kept its own record of the conversation.',
    end: 'It uses the public key to check whether the signature matches its record.'
  },
  primes: {
    title: 'Where do RSA’s numbers come from?',
    start: 'Start with two prime numbers, 3 and 11.',
    end: 'Their product, 33, is part of both keys. In RSA-2048 the product has about 617 digits.'
  },
  factor: {
    title: 'Can someone work out the private key?',
    start: 'It’s easy to split 33 back into its factors, 3 and 11.',
    end: 'Knowing the factors lets you calculate the private exponent. Finding them for a well-chosen 2048-bit number takes too long.'
  },
  modulo: {
    title: 'What’s a remainder?',
    start: 'This dial has 33 marks. Start at zero and take 38 steps.',
    end: 'After one full lap, five steps remain. The remainder when you divide 38 by 33 is 5.'
  },
  period: {
    title: 'How do the two factors help?',
    start: 'The key maker knows 3 and 11. Subtract one from each.',
    end: 'The smallest shared multiple of 2 and 10 is 10. We’ll use it to find two exponents that work together.'
  },
  inverse: {
    title: 'Why do 3 and 7 work together?',
    start:
      'Choose 3 as the public exponent. Look for a partner that makes their product one more than a multiple of ten.',
    end: '3 × 7 = 21. That works! Here the public exponent is 3 and the private exponent is 7.'
  },
  sign: {
    title: 'How does the signature become 16?',
    start: 'Suppose the number prepared for signing is 4. The server raises it to its private exponent, 7.',
    end: 'Divide 16,384 by 33. The remainder, 16, is our example signature.'
  },
  verify: {
    title: 'How does the browser check 16?',
    start:
      'Raise the signature, 16, to the public exponent, 3. Then take the remainder after dividing by 33.',
    end: 'The result is 4. The browser compares it with the number from its own record.'
  },
  'why-four': {
    title: 'Why did we get 4 back?',
    start:
      'Raising a power to another power multiplies the exponents: 7 × 3 = 21. Watch the remainders for powers of four.',
    end: 'The remainders repeat every five steps. Going from the first power to the twenty-first takes exactly four laps.'
  },
  'root-ca': {
    title: 'Who does the browser already trust?',
    start:
      'Before the visit, the browser or operating system already has a list of trusted root authorities.',
    end: 'The X1 root certificate gives the browser a public key. Its system or administrator chose to trust that key.'
  },
  'issuing-ca': {
    title: 'Who let this authority issue certificates?',
    start: 'A certificate authority, or CA, can sign another authority’s certificate.',
    end: 'In this chain, YR1 issues website certificates. YR1 is the issuing CA. The act of issuing a certificate is called issuance.'
  },
  csr: {
    title: 'What does the site send the CA?',
    start:
      'The site puts its name and public key in a request, then signs the request with its private key.',
    end: 'The CA separately checks control of the domain, for example through a DNS record. The private key stays with the site.'
  },
  issue: {
    title: 'What does the CA’s signature certify?',
    start: 'YR1 has checked control of the name and now signs the certificate.',
    end: 'Its signature binds the site name to its public key. Change either field and the signature check fails.'
  },
  exchange: {
    title: 'How do they agree on a secret?',
    start: 'Each side chooses a secret number and calculates a public value from it.',
    end: 'In our small example the browser sent 8 and the server sent 19. Their secret numbers, 6 and 15, stayed put.'
  },
  shared: {
    title: 'Why do both sides get the same number?',
    start:
      'Each side takes the other side’s public value and raises it to its own secret exponent. Here we take remainders after division by 23.',
    end: 'Both get 2. The real X25519 exchange uses very large numbers and performs its calculations on a curve.'
  },
  certificate: {
    title: 'What arrives from the server?',
    start:
      'The shared secret has already yielded keys that protect the handshake. The browser still needs to identify the other end.',
    end: 'The site sent its own certificate and two CA certificates. Receiving a copy doesn’t make it a trusted root.'
  },
  'trust-chain': {
    title: 'Where does the chain end?',
    start: 'The site sent three certificates. The browser checks their signatures.',
    end: 'In this path, trust starts with X1 on the device.'
  },
  'site-name': {
    title: 'What if the site name is different?',
    start:
      'Even when the signatures check out, the browser compares the address with the names on the certificate.',
    end: 'The name matches. The browser also checks validity dates and the authorities’ permission to issue certificates.'
  },
  signature: {
    title: 'Who’s at the other end right now?',
    start:
      'Anyone can show a copy of the certificate. The site signs the record of this particular handshake.',
    end: 'The browser verified the RSA-PSS signature with the certificate’s key. Its peer has access to the site’s private key.'
  },
  keys: {
    title: 'Which key protects the letter?',
    start: 'Both sides derive matching sets of keys from the shared secret and the handshake record.',
    end: 'The request and reply use different keys. The Finished messages confirm that the handshake succeeded.'
  },
  request: {
    title: 'What can someone see on the wire?',
    start: 'The browser encrypts the record containing A with its request key.',
    end: 'The wire carries ciphertext and an authentication tag. The server verifies the tag, opens the record and gets A.'
  },
  integrity: {
    title: 'What if one bit changes?',
    start:
      'The tag depends on the record and the key. The server checks it before releasing data to the application.',
    end: 'The tag matches. The server can give A to the application.'
  },
  reply: {
    title: 'How does A get home?',
    start: 'The server replies with the same letter, using the key for the other direction.',
    end: 'The browser received A. Now try fetching a real one-byte file from this site.'
  },
  'work-root': {
    title: 'What was installed on the work laptop?',
    start: 'An administrator adds the company’s public root certificate to the trusted store.',
    end: 'The laptop can now verify the internal portal. The corporate CA keeps its private key.'
  },
  inspection: {
    title: 'When can the company see the letter?',
    start:
      'With TLS inspection, the browser connects to a corporate proxy and checks the certificate it presents for the site name.',
    end: 'The proxy reads A and encrypts it again for the site. Installing a root alone doesn’t reveal the traffic.'
  },
  'client-cert': {
    title: 'How does the site verify you?',
    start:
      'For mutual TLS, the employee has a personal certificate and a private key on their laptop or token.',
    end: 'At the portal’s request, the client presented its certificate and signed the handshake. The portal checked the client’s chain and signature.'
  }
};

export const sections = {
  Байт: 'One byte',
  'Ключи сайта · под лупой': 'The site’s keys, up close',
  'Подробнее · арифметика подписи RSA': 'A closer look · RSA signature arithmetic',
  'Как шифруется буква A': 'Encrypting the letter A',
  'До визита · выдача сертификата': 'Before the visit · issuing a certificate',
  'Сегодня · браузер знакомится с сайтом': 'Today · the browser meets the site',
  'Передача A': 'Sending A',
  'На работе': 'At work'
};

export const notes = {
  'encrypt-a':
    '41, B6 and F7 are hexadecimal. Each character stands for four bits: 0100 0001 = 41, 1011 0110 = B6, 1111 0111 = F7. We chose our toy key for a single byte. Repeating this mask over a whole message would be insecure.',
  'aes-mask':
    'The page encrypts A with a fresh AES-128-GCM key using Web Crypto. For a 12-byte nonce the first data counter is the nonce followed by 00 00 00 02. AES encrypts that counter. Its first output byte is the mask for A. TLS 1.3 derives the nonce from the directional IV and the record sequence number. The server repeats the calculation and verifies the tag before releasing application data.',
  'why-four':
    'How would RSA itself encrypt A? Pick a toy modulus large enough for 65: 187 = 11 × 17. With public exponent 3, dividing 65³ by 187 leaves 109. With private exponent 27, dividing 109²⁷ by 187 leaves 65. That gives A back. This is bare arithmetic. In our HTTPS connection AES-GCM encrypts the request bytes and RSA signs the handshake.',
  primes:
    'A prime number has only two positive divisors: one and itself. A real RSA key starts with two distinct, randomly chosen large primes.',
  inverse:
    'Our example public key contains 33 and the exponent 3. The private key lets you use the same 33 with exponent 7. Knowing its factors, 3 and 11, lets you find that pair.',
  sign: 'This example isolates the arithmetic. In a real TLS 1.3 handshake, RSA-PSS encodes the data using a hash and a random salt before signing.',
  'root-ca':
    'The operating system or browser supplies and updates the list of roots. An administrator can customise it for an organisation. A root’s own signature doesn’t make it trusted.',
  'issuing-ca':
    'An intermediate CA sits between the site and the root. The issuing CA signs this particular certificate. Its separate key pair lets the root keep its private key elsewhere.',
  csr: 'A certificate signing request is called a CSR. Verifying its signature shows that the requester holds the key. The CA checks control of the domain name separately.',
  issue:
    'The certificate we inspected contained a 2048-bit RSA public key and the name explain.soyspray.vip. Its validity period was 15 November 2026 to 13 February 2027.',
  exchange:
    'This guide follows a full TLS 1.3 handshake with X25519 and an RSA signature. Resumed connections and other key-exchange groups can follow a different path.',
  certificate:
    'The browser can cache an intermediate certificate to help build future chains. Getting a certificate from a site doesn’t give it trusted-root status.',
  'trust-chain':
    'This path was verified on 4 December 2026. The site sent its certificate, YR1 and a copy of Root YR signed by X1. The verifier found ISRG Root X1 in its local store. A client with different roots can build a different path.',
  keys: 'In some older TLS 1.2 modes, RSA encrypted the initial secret. In this TLS 1.3 connection an ephemeral exchange establishes the secret, and RSA confirms who took part.',
  request:
    'Web Crypto on this page calculates the example ciphertext. It encrypts one byte using AES-GCM. Page JavaScript cannot see the real encrypted TLS records.',
  integrity:
    'In this example AES-GCM checks the byte and a 16-byte tag. The drawing shows the start of the tag. Flipping one bit makes decryption with the same key fail.',
  reply:
    'The button sends GET /rsa/A and checks the one-byte response body. The request carries the letter in the file name. The browser may reuse an open connection.',
  'client-cert':
    'A personal certificate goes in the personal store and is paired with a private key. A .p12 or .pfx file can contain both. A key created on a token can sign on that token. The server checks the client’s signature and decides what access to grant.'
};
