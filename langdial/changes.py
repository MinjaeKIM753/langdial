"""Ten change requests for the shop in store.dial. Reference patches are in Dial itself;
hidden tests are seeded random command scripts answered by the reference."""
import os
import random
import re

from .lang import Program, World, render

STORE = open(os.path.join(os.path.dirname(__file__), "store.dial")).read()
DEF = re.compile(r"^fn (\w+)\(.*?(?=^fn |^# ----|\Z)", re.M | re.S)


def merge(source, base):
    """Functions in source replace the functions of the same name in base."""
    mine = set(re.findall(r"(?:^|\})\s*fn\s+(\w+)", source, re.M))
    return DEF.sub(lambda m: "" if m.group(1) in mine else m.group(0), base)


CHANGES = {}


def change(id, text, patch, script, show=2):
    CHANGES[id] = (text.strip(), patch, script, show)


# In patches, "..." parameters are written in full: the plain form of Dial has no marks.
def edit(fn, *pairs):
    """Take a function of the shop in plain form and replace text in it."""
    body = next(m.group(0) for m in DEF.finditer(render(STORE, ())) if m.group(1) == fn)
    for a, b in pairs:
        assert a in body, (fn, a)
        body = body.replace(a, b)
    return body


def usage(name, n):
    return ('sizes["item"] = 5;', f'sizes["item"] = 5; sizes["{name}"] = {n};')


JOURNAL = '  if (!starts_with(out[0], "error")) { journal(line); }'

change("undo", """
Add the command "undo". It takes back the latest command that changed something and has not been taken back yet, and shows "undone " and that command, for example "undone pay 1 500". Undoing several times goes back further, up to the start. With nothing left: "error nothing to undo".
Everything must be as it was before that command, including counters and points. Commands that failed, show and report are not counted, and neither is undo itself: an undo cannot be undone. Mail that was sent stays sent and no new mail is sent. A successful undo is written to the journal like other commands; old journal lines stay.
""", edit("run", ("  let out = [];", "  let out = [];\n  let past = [];\n  let names = [];"), ("""    for shown in handle(line, items, custs, orders, info) { push(out, shown); }""", """    if (line == "undo") {
      if (len(past) == 0) { push(out, "error nothing to undo"); continue; }
      let p = pop(past);
      items = p[0]; custs = p[1]; orders = p[2]; info = p[3];
      push(out, "undone " + pop(names));
      journal(line);
      continue;
    }
    let before = [copy(items), copy(custs), copy(orders), copy_flat(info)];
    let res = handle(line, items, custs, orders, info);
    for shown in res { push(out, shown); }
    let w = split(line, " ")[0];
    if (!starts_with(res[0], "error") && w != "show" && w != "report") { push(past, before); push(names, line); }""")) + """
fn copy(m) { let r = {}; for k in keys(m) { r[k] = slice(m[k], 0, len(m[k])); } return r; }
fn copy_flat(m) { let r = {}; for k in keys(m) { r[k] = m[k]; } return r; }
""", {"undo": 7})

change("quote", """
Add the command "quote NAME SKU:QTY ...". It shows "quote N", where N is the total that "order" with the same customer and items would show right now, after points. Problems are reported exactly as for "order" (there is no id, so "order exists" cannot happen, and "usage" means no items were given). A quote changes nothing at all and is not written to the journal.
Also, "show cust NAME" must now end with " spent N", the amount that decides the level.
""", edit("check_command", ('  if (!has(sizes', '  if (w[0] == "quote") {\n    if (len(w) < 3) { return "usage"; }\n    return check_order(["order", " "] + slice(w, 1, len(w)), items, custs, orders);\n  }\n  if (!has(sizes')) +
       edit("handle", ('  let out = [""];', '''  let out = [""];
  if (w[0] == "quote") {
    let lines = [];
    for part in slice(w, 2, len(w)) { let p = split(part, ":"); push(lines, make_line(p[0], num(p[1]), price_of(p[0], items))); }
    let total = total_of(lines, w[1], items, custs);
    if (custs[w[1]][0] > total) { return ["quote 0"]; }
    return ["quote " + str(total - custs[w[1]][0])];
  }''')) + edit("show_customer", ("str(c[2])", 'str(c[2]) + " spent " + str(c[1])')), {"quote": 8})

change("case", """
Make skus and customer names ignore upper and lower case (A-Z and a-z): "Tea", "tea" and "TEA" are one item. They are always shown the way they were written in the first successful "item" or "cust" command, whatever a later command uses: in results, in error messages such as "stock Tea", in reports, in orders and in the address of mails. Order ids and command words still depend on case.
Reports sort as before, by the shown name. The journal keeps each command exactly as it was typed.
""", edit("handle", ('let w = split(line, " ");', '''let w = canon(split(line, " "), items, custs);''')) + '''
fn lower(text) {
  let up = split("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "");
  let low = split("abcdefghijklmnopqrstuvwxyz", "");
  let out = "";
  for c in split(text, "") {
    let d = c; let i = 0;
    while (i < 26) { if (up[i] == c) { d = low[i]; } i = i + 1; }
    out = out + d;
  }
  return out;
}
fn known(name, names) { for n in names { if (lower(n) == lower(name)) { return n; } } return name; }
fn canon(w, items, custs) {
  let n = len(w);
  if (n > 1 && contains(["item", "stock", "price"], w[0])) { w[1] = known(w[1], keys(items)); }
  if (n > 1 && w[0] == "cust") { w[1] = known(w[1], keys(custs)); }
  if (n > 2 && w[0] == "return") { w[2] = known(w[2], keys(items)); }
  if (n > 2 && w[0] == "show" && w[1] == "item") { w[2] = known(w[2], keys(items)); }
  if (n > 2 && w[0] == "show" && w[1] == "cust") { w[2] = known(w[2], keys(custs)); }
  if (w[0] == "order" && n > 2) {
    w[2] = known(w[2], keys(custs));
    let i = 3;
    while (i < n) {
      let p = split(w[i], ":");
      p[0] = known(p[0], keys(items));
      w[i] = join(p, ":");
      i = i + 1;
    }
  }
  return w;
}
''', {"case": 1})

change("bundle", """
Add bundles: "bundle SKU PRICE PART:QTY ..." shows "bundle SKU". A bundle is sold at PRICE and consists of the given quantities of other items. Problems, in this order: "error usage" without parts or if a part is not written SKU:QTY, "error item exists" if SKU is an item or bundle, "error number" for a price or quantity that is not a positive whole number, "error no item" for an unknown part, "error bundle" if a part is itself a bundle. A part listed twice counts with the sum. Check each of these for the whole command before going on to the next.
A bundle can be ordered, returned, shown and repriced like an item. It has category 1, and weighs as much as its parts. It has no stock of its own: its stock is how many could be made from the stock of its parts now. Ordering it takes its parts out of stock; cancelling or returning puts them back.
An order is only possible if there is enough for everything in it together, counting parts inside bundles; otherwise "error stock X", with X the part or item in short supply that comes first in sorted order (so never a bundle).
"item" or "stock" for a bundle gives "error bundle". "report stock" lists bundles with their stock among the items, but they do not count in "worth".
""", '''
fn parts_of(sku, items) {
  # sku -> units for one piece; a bundle stores its parts after the four item fields as pairs of index, units
  let r = {};
  if (len(items[sku]) == 4) { r[sku] = 1; return r; }
  let names = items["names"];
  let i = 4;
  while (i < len(items[sku])) { r[names[items[sku][i]]] = items[sku][i + 1]; i = i + 2; }
  return r;
}
fn is_bundle(sku, items) { return len(items[sku]) > 4; }
fn skus(items) { let r = []; for k in keys(items) { if (k != "names") { push(r, k); } } return r; }
fn check_bundle(w, items) {
  if (len(w) < 4) { return "usage"; }
  for part in slice(w, 3, len(w)) { if (len(split(part, ":")) != 2) { return "usage"; } }
  if (has(items, w[1])) { return "item exists"; }
  if (check_numbers([w[2]]) != "") { return "number"; }
  for part in slice(w, 3, len(w)) { if (check_numbers([split(part, ":")[1]]) != "") { return "number"; } }
  for part in slice(w, 3, len(w)) { if (!has(items, split(part, ":")[0])) { return "no item"; } }
  for part in slice(w, 3, len(w)) { if (is_bundle(split(part, ":")[0], items)) { return "bundle"; } }
  return "";
}
fn add_bundle(w, items) {
  let sum = {};
  for part in slice(w, 3, len(w)) {
    let p = split(part, ":");
    if (!has(sum, p[0])) { sum[p[0]] = 0; }
    sum[p[0]] = sum[p[0]] + num(p[1]);
  }
  if (!has(items, "names")) { items["names"] = []; }
  let rec = [num(w[2]), 0, 0, 1];
  for s in keys(sum) { push(items["names"], s); push(rec, len(items["names"]) - 1); push(rec, sum[s]); }
  items[w[1]] = rec;
  return "bundle " + w[1];
}
fn stock_of(sku, items) {
  if (!is_bundle(sku, items)) { return items[sku][1]; }
  let best = -1;
  let parts = parts_of(sku, items);
  for p in keys(parts) { let n = items[p][1] / parts[p]; if (best < 0 || n < best) { best = n; } }
  return best;
}
fn grams_of(sku, items) {
  if (!is_bundle(sku, items)) { return items[sku][2]; }
  let sum = 0;
  let parts = parts_of(sku, items);
  for p in keys(parts) { sum = sum + items[p][2] * parts[p]; }
  return sum;
}
fn change_stock(sku, n, items) {
  let parts = parts_of(sku, items);
  for p in keys(parts) { items[p][1] = items[p][1] + n * parts[p]; }
}
''' + edit("check_command", ('  if (!has(sizes', '  if (w[0] == "bundle") { return check_bundle(w, items); }\n  if (!has(sizes'),
           ('  if (w[0] == "item") { return check_numbers(slice(w, 2, 5)); }', '  if (w[0] == "item") {\n    if (has(items, w[1])) { if (is_bundle(w[1], items)) { return "bundle"; } }\n    return check_numbers(slice(w, 2, 5));\n  }'),
           ('return "no item"; }\n    return check', 'return "no item"; }\n    if (w[0] == "stock" && is_bundle(w[1], items)) { return "bundle"; }\n    return check')) +
       edit("handle", ('  if (w[0] == "stock")', '  if (w[0] == "bundle") { out[0] = add_bundle(w, items); }\n  if (w[0] == "stock")')) +
       edit("check_order", ("    if (!has(wanted, p[0])) { wanted[p[0]] = 0; }\n    wanted[p[0]] = wanted[p[0]] + num(p[1]);",
                            "    let parts = parts_of(p[0], items);\n    for s in keys(parts) {\n      if (!has(wanted, s)) { wanted[s] = 0; }\n      wanted[s] = wanted[s] + num(p[1]) * parts[s];\n    }")) +
       edit("report", ("keys(items)", "skus(items)"), ("      worth = worth +", "      if (!is_bundle(sku, items)) { worth = worth +"), ("price_of(sku, items);\n", "price_of(sku, items); }\n")), {"bundle": 5})

change("merge", """
Add the command "merge OLD NEW" for a customer who signed up twice. Customer OLD disappears and NEW takes over everything: points, the amount spent, the amount owed, and all orders of any status. It shows "merged OLD into NEW". Totals of existing orders do not change.
From then on the name OLD means NEW in every command, also after several merges in a row (a into b, then b into c: a means c). Results then show the current name, except that "error customer exists" still comes for "cust OLD". Later mail goes to the current name.
Problems: "error no customer" if either name is unknown, and "error same customer" if both already mean the same one. After merging, "merged" shows the names as typed in the command.
""", edit("handle", ('  let problem =', '  let typed = slice(w, 0, len(w));\n  rename(w, orders);\n  let problem ='), ('  if (w[0] == "item")', '  if (w[0] == "merge") { out[0] = merge(w, typed, custs, orders); }\n  if (w[0] == "item")')) +
       edit("check_command", usage("merge", 3), ('  if (w[0] == "pay") { return', '  if (w[0] == "merge") {\n    if (!has(custs, w[1]) || !has(custs, w[2])) { return "no customer"; }\n    if (w[1] == w[2]) { return "same customer"; }\n  }\n  if (w[0] == "pay") { return'),
            ('!has(orders, w[1])', '!has(orders, w[1]) || w[1] == " "')) + '''
fn current(name, orders) {
  # merged names are kept as pairs in orders[" "], an id no command can contain
  if (!has(orders, " ")) { return name; }
  let a = orders[" "];
  let i = 0;
  while (i < len(a)) { if (a[i] == name) { name = a[i + 1]; } i = i + 2; }
  return name;
}
fn rename(w, orders) {
  if (len(w) == 3 && w[0] == "merge") { w[1] = current(w[1], orders); w[2] = current(w[2], orders); }
  if (len(w) > 1 && w[0] == "cust") { w[1] = current(w[1], orders); }
  if (len(w) > 2 && (w[0] == "order" || w[0] == "show" && w[1] == "cust")) { w[2] = current(w[2], orders); }
}
fn merge(w, typed, custs, orders) {
  let i = 0;
  while (i < 3) { custs[w[2]][i] = custs[w[2]][i] + custs[w[1]][i]; i = i + 1; }
  remove(custs, w[1]);
  for id in keys(orders) { if (id != " " && orders[id][0] == w[1]) { orders[id][0] = w[2]; } }
  if (!has(orders, " ")) { orders[" "] = []; }
  push(orders[" "], w[1]); push(orders[" "], w[2]);
  return "merged " + typed[1] + " into " + typed[2];
}
''', {"merge": 5})

change("expire", """
Add the command "day N", which moves the shop to day N. The shop starts on day 0. N must be a positive whole number ("error number") and later than the current day ("error day"). It shows "day N".
When a new day begins, every order that is still open and was placed 7 or more days before is cancelled in the same way as "cancel" does it, in the order in which the orders were placed. For each, show one more line after "day N": "expired ID N back", where N is the money given back.
Each expired order also sends a mail to its customer: "order ID has expired". Only the day command itself goes to the journal. "show order ID" must now have " day N" at the end, the day on which the order was placed.
""", edit("handle", ("  return out;\n}", '''  if (w[0] == "day") {
    info["day"] = num(w[1]);
    out[0] = "day " + w[1];
    let n = 0;
    while (n < len(keys(info))) {
      n = n + 1;
      for k in keys(info) {
        if (!starts_with(k, "o ")) { continue; }
        if (info[k] / 100000 != n) { continue; }
        let id = slice(k, 2, len(k));
        if (orders[id][1] == "open" && info[k] % 100000 + 7 <= info["day"]) {
          let got = split(cancel(id, items, custs, orders, info), " ");
          push(out, "expired " + id + " " + got[len(got) - 2] + " back");
          mail(orders[id][0], "order " + id + " has expired");
        }
      }
    }
  }
  if (w[0] == "day") { journal(line); }
  return out;
}'''), (JOURNAL, '  if (out[0] != "" && !starts_with(out[0], "error")) { journal(line); }'),
            ("show_one(w[1], w[2], items, custs, orders)", "show_one(w[1], w[2], items, custs, orders) + day_text(w, info)")) + '''
fn day_text(w, info) { if (w[1] == "order") { return " day " + str(info["o " + w[2]] % 100000); } return ""; }
''' + edit("run", ('  info["sales"] = 0;', '  info["sales"] = 0;\n  info["day"] = 0;')) +
       edit("place_order", ('  info["orders"] = info["orders"] + 1;', '  info["orders"] = info["orders"] + 1;\n  info["o " + w[1]] = info["orders"] * 100000 + info["day"];')) +
       edit("check_command", usage("day", 2), ('  if (w[0] == "pay") { return', '  if (w[0] == "day") {\n    if (check_numbers([w[1]]) != "") { return "number"; }\n    if (num(w[1]) <= info["day"]) { return "day"; }\n  }\n  if (w[0] == "pay") { return'),
            ("orders) {\n  let sizes", "orders, info) {\n  let sizes")), {"day": 7})
CHANGES["expire"] = (CHANGES["expire"][0], CHANGES["expire"][1].replace("check_command(w, items, custs, orders);", "check_command(w, items, custs, orders, info);"), *CHANGES["expire"][2:])

change("tax", """
Add the command "tax CATEGORY PERCENT", which sets the tax rate of one category from now on and shows "tax CATEGORY PERCENT". CATEGORY is a positive whole number, PERCENT a whole number from 0 to 100; anything else is "error number". Until changed, category 3 has 0 and every other category has 10.
The tax of an order is now worked out per category, lowest category first: take the amount of its lines, subtract its share of the discount (discount times that amount divided by all goods, rounded down), multiply by the rate and divide by 100, rounded down. The tax is the sum over the categories.
Orders remember the tax they were placed with, and later changes of rates do not affect them. "show order ID" must now have " tax N" at the end with that amount. Returning goods does not change it.
"report sales" gets a third line "tax N": the tax of all orders that are paid or shipped.
""", edit("handle", ('  if (w[0] == "item")', '  if (w[0] == "tax") { info["tax " + str(num(w[1]))] = num(w[2]); out[0] = "tax " + str(num(w[1])) + " " + str(num(w[2])); }\n  if (w[0] == "item")'),
            ("show_one(w[1], w[2], items, custs, orders)", "show_one(w[1], w[2], items, custs, orders) + tax_text(w, info)")) + '''
fn tax_text(w, info) { if (w[1] == "order") { return " tax " + str(info["of " + w[2]]); } return ""; }
fn tax_of(lines, discount, items, info) {
  let goods = goods_total(lines, items);
  let sums = {};
  for line in lines {
    let c = category_of(line_sku(line), items);
    if (!has(sums, c)) { sums[c] = 0; }
    sums[c] = sums[c] + line_amount(line, items);
  }
  let tax = 0;
  for c in keys(sums) {
    let rate = 10;
    if (c == 3) { rate = 0; }
    if (has(info, "tax " + str(c))) { rate = info["tax " + str(c)]; }
    tax = tax + (sums[c] - discount * sums[c] / goods) * rate / 100;
  }
  return tax;
}
''' + edit("total_of", ("items, custs) {", "items, custs, info, id) {"), ("  return goods", '  info["of " + id] = tax_of(lines, discount, items, info);\n  return goods'), ("discount + tax_of(lines, discount, items)", 'discount + info["of " + id]')) +
       edit("place_order", ("total_of(lines, name, items, custs)", "total_of(lines, name, items, custs, info, w[1])")) +
       edit("check_command", usage("tax", 3), ('  if (w[0] == "pay") { return', '  if (w[0] == "tax") {\n    if (check_numbers([w[1]]) != "" || !is_num(w[2])) { return "number"; }\n    if (num(w[2]) < 0 || num(w[2]) > 100) { return "number"; }\n  }\n  if (w[0] == "pay") { return')) +
       edit("report", ('info["refunds"]));', 'info["refunds"]));\n    let t = 0;\n    for id in keys(orders) { if (orders[id][1] == "paid" || orders[id][1] == "shipped") { t = t + info["of " + id]; } }\n    push(out, "tax " + str(t));')), {"tax": 5})

change("limit", """
Add the command "limit NAME N", which sets how much a customer may owe in total and shows "limit NAME N". N is a whole number, 0 or more ("error number"); an unknown name gives "error no customer". Customers without a limit may owe any amount.
An order that would make the customer owe more than the limit gives "error limit N", where N is how much too much it would be, and changes nothing at all. What counts is the amount after points. A limit below what is already owed is allowed; then only orders with a total of 0 are possible.
"show cust NAME" ends with " of N" after the amount owed if there is a limit, for example "ann points 0 level 0 owes 500 of 2000". "report owed" puts " !" after the amount of customers who owe more than their limit.
""", edit("handle", ('  if (w[0] == "item")', '  if (w[0] == "limit") { info["max " + w[1]] = num(w[2]); out[0] = "limit " + w[1] + " " + str(num(w[2])); }\n  if (w[0] == "item")'),
            ('  if (w[0] == "order") {', '''  if (w[0] == "order" && has(info, "max " + w[2])) {
    let lines = [];
    for part in slice(w, 3, len(w)) { let p = split(part, ":"); push(lines, make_line(p[0], num(p[1]), price_of(p[0], items))); }
    let total = total_of(lines, w[2], items, custs) - custs[w[2]][0];
    if (total > 0 && custs[w[2]][2] + total > info["max " + w[2]]) { return ["error limit " + str(custs[w[2]][2] + total - info["max " + w[2]])]; }
  }
  if (w[0] == "order") {'''),
            ("show_one(w[1], w[2], items, custs, orders)", "show_one(w[1], w[2], items, custs, orders) + max_text(w, info)")) + '''
fn max_text(w, info) { if (w[1] == "cust" && has(info, "max " + w[2])) { return " of " + str(info["max " + w[2]]); } return ""; }
''' + edit("check_command", usage("limit", 3), ('  if (w[0] == "pay") { return', '  if (w[0] == "limit") {\n    if (!has(custs, w[1])) { return "no customer"; }\n    if (!is_num(w[2])) { return "number"; }\n    if (num(w[2]) < 0) { return "number"; }\n  }\n  if (w[0] == "pay") { return')) +
       edit("report", ('{ push(out, name + " " + str(custs[name][2]));', '{\n        let mark = "";\n        if (has(info, "max " + name)) { if (custs[name][2] > info["max " + name]) { mark = " !"; } }\n        push(out, name + " " + str(custs[name][2]) + mark);')), {"limit": 5})

change("change", """
Add the command "change ID SKU QTY", which sets how many units of an item an order has, and shows "changed ID N" with the new total of the order. QTY is a whole number, 0 or more.
Problems, in this order: "error usage", "error no order", "error no item", "error number", "error status S" if the order is not open, "error part paid" if anything has been paid, "error stock SKU" if there is too little stock for the additional units, "error empty" if the order would have no lines left.
If the order has the item already, its first line with that item gets the new quantity and keeps its unit price, and any other lines with the item are removed. If not, a line with today's price is added at the end, unless QTY is 0. With QTY 0, all lines of the item are removed.
Stock changes accordingly. The total is worked out again like for a new order: the points used for the order go back to the customer first, then points are used again, as many as possible. The level is that of today. The amount owed follows the new total. If the new total is 0, the order counts as paid, as it would for a new order.
""", '''
fn change(id, sku, n, items, custs, orders, info) {
  let order = orders[id];
  if (order[1] != "open") { return "error status " + order[1]; }
  if (order[3] != "0") { return "error part paid"; }
  let had = 0;
  let lines = [];
  for line in order_lines(order) {
    if (line_sku(line) != sku) { push(lines, line); continue; }
    if (had == 0 && n > 0) { push(lines, make_line(sku, n, line_price(line))); }
    had = had + line_count(line);
  }
  if (had == 0 && n > 0) { push(lines, make_line(sku, n, price_of(sku, items))); }
  if (n - had > stock_of(sku, items)) { return "error stock " + sku; }
  if (len(lines) == 0) { return "error empty"; }
  change_stock(sku, had - n, items);
  change_points(order[0], num(order[4]), custs);
  change_owed(order[0], -num(order[2]), custs);
  let total = total_of(lines, order[0], items, custs);
  let used = custs[order[0]][0];
  if (used > total) { used = total; }
  total = total - used;
  change_points(order[0], -used, custs);
  change_owed(order[0], total, custs);
  orders[id] = [order[0], "open", str(total), "0", str(used)] + lines;
  if (total == 0) { finish_payment(id, custs, orders, info); }
  return "changed " + id + " " + str(total);
}
''' + edit("handle", ('  if (w[0] == "item")', '  if (w[0] == "change") { out[0] = change(w[1], w[2], num(w[3]), items, custs, orders, info); }\n  if (w[0] == "item")')) +
       edit("check_command", usage("change", 4), ('  if (w[0] == "pay") { return', '  if (w[0] == "change") {\n    if (!has(orders, w[1])) { return "no order"; }\n    if (!has(items, w[2])) { return "no item"; }\n    if (!is_num(w[3])) { return "number"; }\n    if (num(w[3]) < 0) { return "number"; }\n  }\n  if (w[0] == "pay") { return')), {"change": 8})

change("decimals", """
Show and read all money with decimals. Inside, the shop keeps counting in cents; 1 is now 100 cents.
Every amount of money in the output has exactly two decimals, such as 12.50 or 0.05: prices, totals, what is left to pay, money back, amounts owed, worth and sales. Points, levels, stock and quantities stay as they are. Error messages do not change.
In "item", "price" and "pay", the amount may be written as 12, 12.5 or 12.50, with at least one digit before the point and one or two after it. Anything else, a minus sign, or an amount of zero is "error number". GRAMS and CATEGORY are still whole numbers. The journal keeps commands as typed.
""", '''
fn cents(text) {
  let p = split(text, ".");
  if (len(p) > 2) { return -1; }
  for q in p { if (len(q) == 0) { return -1; } for c in split(q, "") { if (!is_num(c)) { return -1; } } }
  if (len(p) == 1) { return num(text) * 100; }
  if (len(p[1]) > 2) { return -1; }
  if (len(p[1]) == 1) { return num(p[0]) * 100 + num(p[1]) * 10; }
  return num(p[0]) * 100 + num(p[1]);
}
fn money(n) {
  let c = n % 100;
  if (c < 10) { return str(n / 100) + ".0" + str(c); }
  return str(n / 100) + "." + str(c);
}
''' + edit("check_command", ('if (w[0] == "item") { return check_numbers(slice(w, 2, 5)); }', 'if (w[0] == "item") { if (cents(w[2]) <= 0) { return "number"; } return check_numbers(slice(w, 3, 5)); }'),
           ('    return check_numbers([w[2]]);\n', '    if (w[0] == "price") { if (cents(w[2]) <= 0) { return "number"; } return ""; }\n    return check_numbers([w[2]]);\n'),
           ('if (w[0] == "pay") { return check_numbers([w[2]]); }', 'if (w[0] == "pay") { if (cents(w[2]) <= 0) { return "number"; } return ""; }')) +
       edit("handle", ("set_price(w[1], num(w[2])", "set_price(w[1], cents(w[2])"), ("pay(w[1], num(w[2])", "pay(w[1], cents(w[2])")) +
       edit("add_item", ("[num(w[2])", "[cents(w[2])")) + edit("set_price", ("str(old)", "money(old)"), ("str(price)", "money(price)")) +
       edit("place_order", ('" " + str(total);', '" " + money(total);')) + edit("pay", ("str(order_open(order)) +", "money(order_open(order)) +")) +
       edit("cancel", ("str(back)", "money(back)")) + edit("return_goods", ('" " + str(back)', '" " + money(back)')) +
       edit("show_item", ("str(price_of", "money(price_of")) + edit("show_customer", ("str(c[2])", "money(c[2])")) +
       edit("show_order", ('" " + order[2] +', '" " + money(num(order[2])) +')) +
       edit("report", ("str(worth)", "money(worth)"), ('str(info["sales"]', 'money(info["sales"]'), ('push(out, name + " " + str(', 'push(out, name + " " + money('), ("str(sum)", "money(sum)")), {"decimals": 1})


# ---- random scripts

def script(cid, seed, length):
    r = random.Random(f"{cid}-{seed}")
    skus, names = ["tea", "cup", "book", "nut"], ["ann", "bob", "cy"]
    if cid == "case":
        vary = lambda x: r.choice([x, x, x.upper(), x.title()])
    else:
        vary = lambda x: x
    dec = lambda n: r.choice([f"{n // 100}.{n % 100:02d}", f"{n // 100}.{n % 100:02d}", str(n // 100), f"{n // 100}.{n // 10 % 10}", f"{n // 100}.", "-1.50", "1.234"][:4 if r.random() < .9 else 7]) if cid == "decimals" else str(n)
    out, ids, day, bundles = [], [], 0, []
    sku = lambda: vary(r.choice(skus + bundles * 2)) if r.random() < .97 else "zip"
    name = lambda: vary(r.choice(names)) if r.random() < .97 else "zed"
    oid = lambda: r.choice(ids[-4:]) if ids and r.random() < .96 else "99"
    parts = lambda: " ".join(f"{sku()}:{r.choice([1, 1, 2, 3, 10, 12, 0]) if r.random() < .3 else r.randint(1, 4)}" for _ in range(r.choice([1, 1, 2, 3])))
    for s, (p, g, c) in zip(skus, [(r.randint(200, 2500), 120, 1), (r.randint(50, 400), 340, 2), (r.randint(900, 4000), 700, 3), (r.randint(20, 300), 60, r.choice([1, 2, 4]))]):
        out += [f"item {vary(s)} {dec(p)} {g} {c}", f"stock {vary(s)} {r.choice([12, 60, 200])}"]
    out += [f"cust {vary(n)}" for n in names[:r.choice([2, 3])]]
    new = CHANGES[cid][2]
    menu = {"order": 14, "pay": 12, "ship": 7, "cancel": 5, "return": 6, "show cust": 4, "show order": 5, "show item": 3, "report": 5, "price": 3, "stock": 2, "item": 1, "cust": 1, "bad": 1, **{k: 2 * v for k, v in new.items() if k not in ("case", "decimals")}}
    owes = {}
    while len(out) < length:
        k = r.choices(list(menu), list(menu.values()))[0]
        if k == "order":
            i = str(len(ids) + 1) if r.random() < .96 else oid()
            out.append(f"order {i} {name()} {parts()}")
            ids.append(i)
        elif k == "pay":
            i = oid()
            # the whole open amount is filled in later by fix()
            out.append(f"pay {i} " + ("ALL" if r.random() < .75 else dec(r.randint(1, 900))))
        elif k in ("ship", "cancel"):
            out.append(f"{k} {oid()}")
        elif k == "return":
            out.append(f"return {oid()} {sku()} {r.choice([1, 1, 2, 3])}")
        elif k.startswith("show"):
            out.append(k + " " + {"show cust": name, "show order": oid, "show item": sku}[k]())
        elif k == "report":
            out.append("report " + r.choice(["stock", "sales", "owed"]))
        elif k == "price":
            out.append(f"price {sku()} {dec(r.randint(20, 3000))}")
        elif k == "stock":
            out.append(f"stock {sku()} {r.randint(1, 30)}")
        elif k == "item":
            out.append(f"item {sku()} {dec(r.randint(20, 3000))} {r.randint(10, 900)} {r.randint(1, 4)}")
        elif k == "cust":
            out.append(f"cust {name()}")
        elif k == "bad":
            out.append(r.choice(["pay 1", "order 1 ann", "ship", "nothing", "order 50 ann tea", "order 51 ann tea:x", "report all", "stock tea -4"]))
        elif k == "undo":
            out += ["undo"] * r.choice([1, 1, 2])
        elif k == "quote":
            q = f"{name()} {parts()}"
            out.append("quote " + q)
            if r.random() < .5:
                ids.append(str(len(ids) + 1))
                out.append(f"order {ids[-1]} {q}")
        elif k == "bundle":
            b = f"set{len(bundles) + 1}"
            ps = " ".join(f"{r.choice(skus + bundles) if r.random() < .15 else r.choice(skus)}:{r.randint(1, 3)}" for _ in range(r.choice([1, 2, 2, 3])))
            out.append(f"bundle {b if r.random() < .9 else 'tea'} {r.randint(300, 4000)} {ps}" if r.random() < .93 else r.choice([f"bundle {b} 5", f"bundle {b} x tea:1", f"bundle {b} 5 zip:1", f"bundle {b} 5 zip:0 tea"]))
            if len(out[-1].split(" ")) > 3 and out[-1].split(" ")[1] == b and b not in bundles:
                bundles.append(b)
        elif k == "merge":
            out.append(f"merge {name()} {name()}")
        elif k == "day":
            day += r.choice([1, 2, 3, 5, 8, 0])
            out.append(f"day {day}" if r.random() < .95 else "day x")
        elif k == "tax":
            out.append(f"tax {r.choice([1, 2, 3, 4, 4, 'x'] if r.random() < .2 else [1, 2, 3, 4])} {r.choice([0, 5, 7, 19, 25] if r.random() < .9 else [101, -1, 'x'])}")
        elif k == "limit":
            out.append(f"limit {name()} {r.choice([0, 500, 2000, 4000, 9000] if r.random() < .93 else [-5, 'x'])}")
        elif k == "change":
            out.append(f"change {oid()} {sku()} {r.choice([0, 0, 1, 2, 3, 5, 11, 70]) if r.random() < .95 else 'x'}")
    return out


def reference(cid):
    patch = CHANGES[cid][1]
    return Program(patch, (), merge(patch, render(STORE, ())))


def fix(cid, lines):
    """Replace "pay ID ALL" by the amount that is really open, found with the reference."""
    p, done = reference(cid), []
    for l in lines:
        if l.endswith(" ALL"):
            i, left = l.split(" ")[1], None
            shown = p.call("run", [done + [f"pay {i} " + ("0.01" if cid == "decimals" else "1")]], World(clock=5), 10 ** 7)[-1]
            m = re.fullmatch(r"paid \S+ ([\d.]+) left", shown)
            if m:
                left = int(m[1].replace(".", "")) + 1
            l = f"pay {i} " + ("1" if left is None else f"{left // 100}.{left % 100:02d}" if cid == "decimals" else str(left))
        done.append(l)
    return done


def cases(cid):
    """Two short visible scripts, then hidden ones."""
    return [[fix(cid, script(cid, n, size))] for n, size in enumerate([22, 26] + [35] * 6 + [70] * 10)]
