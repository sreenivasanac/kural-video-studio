/** Zero-dependency browser WebAuthn helpers producing JSON matching py_webauthn. */

export function isWebAuthnSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.PublicKeyCredential !== 'undefined' &&
    typeof navigator !== 'undefined' &&
    typeof navigator.credentials !== 'undefined'
  );
}

export function base64UrlToBytes(input: string): Uint8Array<ArrayBuffer> {
  const padded = input.replace(/-/g, '+').replace(/_/g, '/');
  const padLen = (4 - (padded.length % 4)) % 4;
  const binary = window.atob(padded + '='.repeat(padLen));
  const buffer = new ArrayBuffer(binary.length);
  const bytes = new Uint8Array(buffer);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export function bytesToBase64Url(buffer: ArrayBuffer | Uint8Array): string {
  const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer);
  let binary = '';
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return window.btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

type RawDescriptor = {
  id: string;
  type?: PublicKeyCredentialType;
  transports?: AuthenticatorTransport[];
};

export async function createPasskeyCredential(
  publicKeyJson: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  const user = (publicKeyJson.user ?? {}) as Record<string, unknown>;
  const exclude = Array.isArray(publicKeyJson.excludeCredentials)
    ? (publicKeyJson.excludeCredentials as RawDescriptor[])
    : [];

  const options: PublicKeyCredentialCreationOptions = {
    ...(publicKeyJson as unknown as PublicKeyCredentialCreationOptions),
    challenge: base64UrlToBytes(String(publicKeyJson.challenge ?? '')),
    user: {
      ...(user as unknown as PublicKeyCredentialUserEntity),
      id: base64UrlToBytes(String(user.id ?? '')),
    },
    excludeCredentials: exclude.map((cred) => ({
      id: base64UrlToBytes(cred.id),
      type: cred.type ?? 'public-key',
      transports: cred.transports,
    })),
  };

  const created = (await navigator.credentials.create({
    publicKey: options,
  })) as PublicKeyCredential | null;

  if (!created) {
    throw new Error('Passkey registration was cancelled.');
  }

  const response = created.response as AuthenticatorAttestationResponse;
  const transports =
    typeof response.getTransports === 'function' ? response.getTransports() : [];

  return {
    id: created.id,
    rawId: bytesToBase64Url(created.rawId),
    type: created.type,
    authenticatorAttachment: created.authenticatorAttachment ?? undefined,
    clientExtensionResults: created.getClientExtensionResults(),
    response: {
      attestationObject: bytesToBase64Url(response.attestationObject),
      clientDataJSON: bytesToBase64Url(response.clientDataJSON),
      transports,
    },
  };
}

export async function getPasskeyAssertion(
  publicKeyJson: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  const allow = Array.isArray(publicKeyJson.allowCredentials)
    ? (publicKeyJson.allowCredentials as RawDescriptor[])
    : [];

  const options: PublicKeyCredentialRequestOptions = {
    ...(publicKeyJson as unknown as PublicKeyCredentialRequestOptions),
    challenge: base64UrlToBytes(String(publicKeyJson.challenge ?? '')),
    allowCredentials:
      allow.length > 0
        ? allow.map((cred) => ({
            id: base64UrlToBytes(cred.id),
            type: cred.type ?? 'public-key',
            transports: cred.transports,
          }))
        : undefined,
  };

  const assertion = (await navigator.credentials.get({
    publicKey: options,
  })) as PublicKeyCredential | null;

  if (!assertion) {
    throw new Error('Passkey sign-in was cancelled.');
  }

  const response = assertion.response as AuthenticatorAssertionResponse;
  return {
    id: assertion.id,
    rawId: bytesToBase64Url(assertion.rawId),
    type: assertion.type,
    authenticatorAttachment: assertion.authenticatorAttachment ?? undefined,
    clientExtensionResults: assertion.getClientExtensionResults(),
    response: {
      authenticatorData: bytesToBase64Url(response.authenticatorData),
      clientDataJSON: bytesToBase64Url(response.clientDataJSON),
      signature: bytesToBase64Url(response.signature),
      userHandle: response.userHandle ? bytesToBase64Url(response.userHandle) : null,
    },
  };
}
