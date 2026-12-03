# The banks' charge emails

This is what Joy's reader (`SRC/joy/charges.py`) has to
recognize. It was first recorded from Ana's screenshots on 2026-09-24.
The same day, six real Qik emails that Ana forwarded confirmed the charge
layout and showed the reversal one. Later that day, the first real
redirects came in, a Qik charge and a BHD charge, and the BHD one confirmed
BHD's charge layout. On 2026-09-25 two real BHD transfer emails taught it
to set transfers aside. On 2026-09-26 two declined Qik charges taught it
to set those aside too. The amounts and times below are made up. The card
endings and the family's addresses are kept in the data half, not here.

## How the emails reach her

- **Ana's Outlook.com inbox** (set up 2026-09-24). A rule named
  *Cargos para la Secretaria* has the condition **De** (from)
  `notificaciones@qik.do` or `Alertas@bhd.com.do`, and the action
  **Redirigir a** `household@example.com`.
  - *Detener el procesamiento de más reglas* is off, so Ana's other
    rules still run.
  - A redirect keeps the bank as the sender, which matters because the
    reader checks the sender. The original stays in her inbox.
  - **A redirect does not keep the bank's signature.** Outlook rebuilds
    the email as it redirects it, so Gmail finds the bank's signature
    broken (*body hash did not verify*). The first two real redirects, on
    2026-09-24, both arrived unproven for that reason. So the reader
    proves a redirect with two other records (`redirected_by` in
    `charges.py`), and Beto approved that proof the same day:
    - Gmail's record shows that her mailbox sent it. The envelope sender
      is her own address with `+SRS=…` added, which Outlook writes only
      for a redirect, and Outlook signed the email.
    - Outlook's record, written when the bank's email reached her, shows
      the bank's signature passed. That record is not signed, so there
      must be exactly one: a forged one would sit beside Outlook's own.
- **Joy's Gmail** has a filter:
  `from:(notificaciones@qik.do OR alertas@bhd.com.do)`, set to *Never send
  it to Spam*. Write the "OR" in capitals: a comma between the addresses
  may be read as "from both at once", which no email ever is.
- **Beto's inbox is Gmail.** Adding Joy as a forwarding address
  sends a confirmation to her inbox, from `forwarding-noreply@google.com`.
  There is no code to type: the confirmation is a link in that email, on
  `mail-settings.google.com`. Its forwarding filter is described below.
- **Forwarding one by hand also works.** Beto and Ana chose on
  2026-09-24 that their own forwards count, which covers a charge the rule
  missed, such as one from before the rule existed. A plain Outlook
  *Forward* makes Ana the sender and drops the bank's signature, so the
  reader proves it another way. Three things must all hold:
  - her address is in the list of theirs (`charges.py family`, kept in the
    data half);
  - Gmail recorded a DMARC pass for it;
  - the forwarded header names the bank's address.

  *Forward as attachment* is not needed.
- **Every forwarding address goes in the never-spam filter too.** On
  2026-09-24 Gmail put all six of Ana's first forwards in Spam, because
  the filter named only the banks. The filter's list should read
  `from:(notificaciones@qik.do OR alertas@bhd.com.do OR <Ana's address> OR
  <Beto's address>)`. The scan reads Spam anyway, and says when it found
  something there.
- **In a filter's From box, type only the addresses**, joined by `OR`.
  Gmail wraps the box in `from:( )` itself. A box that already says
  `from:(…)` becomes `from:(from:(…))`, which matches nothing. Checked
  against her mailbox on 2026-09-24: 0 matches doubled, 6 single. After
  saving, the filter list should show `from:(` once.
- **Beto's inbox forwards through a Gmail filter** (set up 2026-09-24),
  `from:(notificaciones@qik.do OR alertas@bhd.com.do)` → *Forward it to*
  Joy. Its *Forwarding* setting stays on *Disable forwarding*,
  because the other choice forwards all of his mail. Gmail's forwarding
  keeps the bank as the sender, like Outlook's redirect. Unlike Outlook's
  redirect, it also keeps the bank's signature: the first one, a BHD
  transfer on 2026-09-24, arrived signed by the bank.

## Qik (Qik Mastercard, blue amounts)

| | |
|---|---|
| From | `notificaciones@qik.do` |
| Subject | `Usaste tu tarjeta de crédito Qik` |
| Charges per email | one |

The body, in order:

- `¡Hola <NOMBRE COMPLETO>!`, then `Tarjeta 53*************NNNN`.
- `Se hizo una transacción de RD$ 1,234.56 en <COMERCIO> con tu tarjeta crédito Qik que termina en 53*************NNNN`.
- A table with four rows:
  - `Localidad`: the merchant, such as `PedidosYa*Market`;
  - `Fecha y hora`: such as `09-23-2026 04:30 PM (AST)`;
  - `Monto`: such as `RD$ 1,234.56`;
  - `Balance Disponible`: such as `RD$ 5,000.00`.
- Help text, a phone number, `ayuda@qik.com.do` (a different domain from
  the sender's), and an anti-fraud notice.

Traps:

- **The date is month-day-year**, `09-23-2026`, with a 12-hour clock and
  `(AST)`, which is UTC−4.
- **No dollar charge has been seen yet.** So far `RD$` is the only
  currency marker.
- **Charges of `RD$ 1.00` appear**, for example when signing up for
  PedidosYa Plus. They are likely card checks, so ask before recording
  one.
- **`Balance Disponible` is the card's available credit** after the charge,
  not a bank balance. Later, it could keep `Tarjetas` current: the card
  balances that move, which Beto and Ana said they would like (PHASE2.md
  §12).
- **In the HTML the sentence can wrap** before the card number, so the
  reader joins the lines before it reads the sentence.
- **The reader checks the email against itself.** The amount must match
  `Monto`, the merchant must match `Localidad`, and the card at the top
  must match the sentence's. If any one differs, the email is shown, not
  guessed.

### Qik reversals

| | |
|---|---|
| From | `notificaciones@qik.do` |
| Subject | `Se reversó una transacción en tu tarjeta de crédito Qik` |

The body: `¡Hola, <NOMBRE>!`, `Tarjeta Crédito 53*************NNNN`, then
`Ha sido reversada la transacción de RD$ 1,234.56 en <COMERCIO> con tu
Tarjeta de Crédito Qik que termina en *NNNN. Los fondos ya están
disponibles en tu tarjeta.`. After that come four rows:
- `Estatus`: `Reversada`;
- `Fecha y hora`: the reversal's time, not the charge's;
- `Monto`;
- `Lugar`.

Traps:

- **A reversal is not a charge, and it cancels one.** On 2026-09-23 a
  supermarket charge was reversed 41 minutes later, and the purchase was
  charged again at once for a slightly different amount. Recording both
  charges would have counted the purchase twice. The reversal gives the
  amount and merchant of the charge it cancels, but not that charge's
  time. So the reader pairs it with the latest earlier charge on the same
  card with the same amount and merchant, within 30 days, and passes
  neither on.
- **A reversal whose charge was already recorded** means the entry has to
  come out. That is a change of its own, so the scan shows it to Beto and
  Ana.

### Qik declined charges: read, and set aside

| | |
|---|---|
| From | `notificaciones@qik.do` |
| Subject | `Se hizo una transacción con tu tarjeta de crédito Qik` |

Seen on 2026-09-26: Ana had locked her card against fraud and forgot, so
McDonald's declined it twice, a minute apart, and two emails came. She
unlocked it, and the charge went through as a normal charge email.

The body: `¡Hola, <NOMBRE>!`, `Tarjeta 53*************NNNN`, then the same
opening as a charge, `Se hizo una transacción de RD$ 1,234.56 en
<COMERCIO> con tu tarjeta de crédito Qik que termina en *NNNN`. Then six
rows:
- `Comercio`: the merchant;
- `Fecha y hora`: as in a charge;
- `Status`: `Declinado`;
- `Monto`;
- `Motivo`: why, such as `Balance Insuficiente`;
- `Balance Disponible`.

Traps:

- **It opens exactly like a charge.** What tells them apart is the table:
  a `Status` row means this layout. The sentence also differs slightly
  (`tarjeta de crédito`, and `*NNNN` rather than the full mask).
- **No money moved,** so the reader logs it and passes nothing on. The
  retry that goes through arrives as its own charge email.
- **Only `Status` = `Declinado` is set aside.** Any other status in this
  layout has not been seen, so it stays ⚠️ until someone looks.

## BHD (Visa Premia, green amounts)

| | |
|---|---|
| From | `Alertas@bhd.com.do` (display name `BHD`) |
| Subject | `BHD Notificación de Transacciones` |
| Charges per email | a table; one row seen so far, but the reader must handle several |

The body:

- `Visa Premia # NNNN`. Then, under `Detalle de Criterios`:
  `Te notificamos la transacción realizada con tu Tarjeta Visa Premia #
  NNNN`, and a phone number.
- Under `Detalle de Transacciones`, a table with the columns
  `Fecha | Moneda | Monto | Comercio | Estado | Tipo`. For example,
  `15/09/2026 04:08 pm | US | $123.45 | SHEIN.COM | Aprobada | Compra`, or
  `14/09/2026 11:01 pm | RD | $456.00 | LA SIRENA J CONTRERAS | Aprobada | Compra`.

Traps:

- **The date is day/month/year**, `15/09/2026`, the opposite of Qik's.
  The clock is 12-hour with a lowercase `am`/`pm`, and no time zone is
  given (it is AST). A generic date parser would swap days and months,
  which is exactly the error that broke 51 ledger dates. Each bank gets
  its own fixed format.
- **The currency is the `Moneda` column** (`RD` or `US`). The amount
  carries a `$` in both currencies.
- **Only `Estado` = `Aprobada` with `Tipo` = `Compra` is a charge.** Any
  other value, such as a reversal or a declined charge, is not recorded:
  the reader shows it to Beto and Ana instead.

## BHD transfers: read, and set aside

| | |
|---|---|
| From | `Alertas@bhd.com.do` (display name `Alertas BHD`) |
| Subject | the transfer's type, below |
| Transfers per email | one |

One email serves every transfer. After `Estimado(a): <NOMBRE>` and `A
continuación la información relacionada a tu transacción:`, one table has
eight rows, always in this order, each a label beside its value:

- `Producto origen:` and `Producto destino:`, masked, such as
  `xxxxxxxxxxxx1234` for a card or `DO00BCBH000000000XXXXXXX1234` for an
  account;
- `Descripción:`, whatever the sender typed, often empty;
- `Monto:`, such as `RD$ 1,234.00`;
- `Beneficiario:`, such as `VISA PREMIA BHD` or a person's name;
- `Número de confirmación:`, such as `M00-0000-0000-0000-0`;
- `Fecha y hora de la transacción:`, such as `24/09/2026 - 2:05 PM`;
- `Tipo de transacción:`, which is also the subject.

Two types have been seen, and Beto said neither is spending:

- *Transacciones entre productos BHD y a otros Bancos* (2026-09-24): a
  transfer from his account to Ana's.
- *Transacciones entre mis productos* (2026-09-25): a payment to her Visa
  Premia. Its purchases were already recorded one by one as charges, so
  paying the card records nothing. Both products show the card's number.

The reader reads them and logs them, and passes nothing on, so nothing
reaches *Finance*. Traps:

- **Only these two types are set aside.** Another type in the same email,
  such as a bill payment, could be spending, so it stays ⚠️ until someone
  looks at it and its type is added (`BHD_TRANSFER_TYPES` in `charges.py`).
- **The date is day first, like BHD's charges, but written differently**:
  ` - ` between the date and the time, an uppercase `AM`/`PM`, and no
  leading zero on the hour (`2:05 PM`). The reader has a format for each.
- **`Descripción` is free text** typed by whoever made the transfer, so the
  reader never keeps it.
- **A transfer to anyone else is set aside too.** The other-banks type can
  pay anyone, a landlord or a school for example, and Beto has confirmed
  only transfers between the two of them. Whether those should be shown
  somewhere is still open.

## Emails from the same banks that are not charges

- From `Alertas BHD`: transfers, set aside (above).
- From `Banco BHD` (`servicios@bhd.com.do`), *Estado de cuenta …*: the
  monthly statements (below).
- From `BHD en contacto`: marketing.

## Monthly statements

Found in Beto's Gmail on 2026-10-30. The same day, Beto and Ana each
forwarded their latest statements, and those taught the reader
(`SRC/joy/statements.py`) both card layouts. Each statement is a PDF
attached to the email. The charge reader leaves these emails alone:
none of their senders is in its `SENDERS`, and a hand forward names a
sender it does not know.

| Bank | From | Subject | Locked | Read |
|---|---|---|---|---|
| Qik, credit card | `no-reply-qik@qik.com.do` | `Estado de cuenta de tu Tarjeta de Crédito QIK` | no | yes |
| BHD, credit card | `servicios@bhd.com.do` | `Estado de cuenta de tu cuenta tarjeta de credito BHD` | the holder's cédula | yes |
| BHD, savings | `servicios@bhd.com.do` | `Estado de cuenta de tu cuenta de ahorro del BHD` | the holder's cédula | no: filed only |
| Scotiabank, VISA GOLD | `estadosdecuenta@caribe.scotiabank.com` | `Estado de cuenta de su tarjeta de Crédito Scotiabank: VISA GOLD` | not known | not forwarded |

The cédula is written without dashes. Each PDF opens with its own
holder's cédula, so the reader tries each one on the machine.

### How they reach her

- **Beto's Gmail** (set up 2026-10-30): two filters,
  `from:(no-reply-qik@qik.com.do) subject:(Estado de cuenta)` and
  `from:(servicios@bhd.com.do) subject:(Estado de cuenta)`, each forwarding
  to Joy. The subject is needed because `servicios@bhd.com.do`
  sends other mail too.
- **Her never-spam filter** also names both statement senders.
- **Ana's Outlook** (set up 2026-10-30): a second rule, *Estados de
  cuenta para la Secretaria*, with the conditions **De** both statement
  senders and **El asunto incluye** `Estado de cuenta`, and the action
  **Redirigir a** Joy. *Detener el procesamiento de más reglas*
  is off. Its redirects are proven like a charge's (`redirected_by`), but
  none had arrived yet when this was written.
- **A hand forward counts**, proven like a charge's: her address, Gmail's
  DMARC pass, and a forwarded header that names the bank's statement
  address. Outlook's *Forward* keeps the PDF.

### Qik's layout

- Page 1 lists the holder's name, then `Período: 16 sep - 15 oct 2026`,
  `Fecha de corte: 15 oct 2026`, `Límite Aprobado: RD$ …`, the card
  (`************NNNN`), `Fecha Límite de Pago` (`10 nov 2026`), `Balance al
  corte`, `Monto mínimo a pagar` and `Balance al corte anterior`.
- The rows, over every page: `Fecha` (dd/mm/yyyy), `Entrada` (the posted
  date), `Descripción`, `Monto`. A credit is `- RD$ …`. A long description
  wraps onto a second line. Each field is on a line of its own in the
  PDF's text.
- **Each cardholder has their own cycle.** Ana's card runs from the 16th
  to the 15th; Beto's from the 26th to the 25th.
- **`Compras y retiros` and `Pagos realizados` do not add up** to the
  balance: fees are left out of one, and returns and cashback are counted
  in the other. The check uses only the previous balance, the rows and the
  closing balance.
- **Cashback** is a credit row,
  `Payment Return/prepaid Activation And Load/prepaid Load - Recompensas
  Qik Rebate`. The reader shortens it to `Recompensas Qik (cashback)`.
- **A return can name a different merchant from the charge with the same
  amount** (on 2026-09-26, a Pricesmart return matched a McDonald's charge
  of the same amount). The reconciliation pairs a return by merchant first.
- **A dollar row has not been seen**, so it is not read.

### BHD's card layout

- Page 1 lists the card (`NNNNNN******NNNN`), the cut and due dates
  (dd/mm/yyyy, in that order), and the limit (`RD$ … y US$ …`). Then come
  `Balance anterior`, `Compras y créditos` (which are really payments and
  credits), `Compras y débitos` and `Pago mínimo total`, each in pesos and
  in dollars. The closing balance has no label there.
- The closing balance is read from page 2's table at its foot: eight
  figures for pesos and eight for dollars, *Pago total, Tarjeta de
  crédito* being the sixth.
- The rows on page 2 come in two sections, `TRANSACCIONES EN PESOS RD$` and
  `TRANSACCIONES EN DOLARES US$`. Each row has the transaction date and the
  posted date (dd/mm, **no year**), the card's last four as a reference
  (none on payments and credits), the concepto, and a figure under
  `Débito` or `Crédito`. **Only its position tells the two apart**, so the
  reader reads words by position. Each section ends with its totals, which
  must match the rows and page 1.
- The year comes from the cut date. A month after the cut's month belongs
  to the year before.
- **`INTERES SI OPTA X FINAN`** on page 3 is what financing would cost. It
  is not a charge. The rows' check keeps it out.
- Credits that are not payments: `CANJE DE ESTRELLAS` (stars redeemed) and
  `AHORRO SUPERM.` (a supermarket discount).
- Dollars are billed in dollars. The statement shows no exchange rate.

### Traps

- **Beto's cards are not in the ledger** (`ERWIN/WORKBOOK.md`,
  2026-09-27), so his statements are only reported, never matched.
  `Tarjetas` row 12, *Mastercard 2* at Qik,
  matches his Qik card. Ask him before treating it as his.
- **The password is a government ID.** It never goes in the repo,
  OneDrive or a chat. It stays on each machine, beside Joy's
  Google secrets (`statements.py key`).

## Not charges: Banreservas

Banreservas emails too, from `notificaciones@banreservas.com`
(*Notificación de Consumo*, for a card called `ESTANDAR`). Ana said on
2026-09-24 that they have no credit card there: their cards are Qik and
BHD only. So these emails are not charges, and the forwarding rules leave
them out.

## Still to learn

- **Beto's cards.** He has cards at the same two banks (2026-09-24),
  so his emails are probably in the same formats. They will show his card
  endings.
- **Qik in dollars**, and any other Qik email type, such as payments.
- **BHD with several rows, or in dollars.** Its first real email had one
  row in `RD`.
- **BHD transfers in dollars, and the transfer email's other types.**
