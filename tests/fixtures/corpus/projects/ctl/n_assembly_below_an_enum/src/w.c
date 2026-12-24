#include "w.h"
enum verdict classify(const struct iphdr *ip, size_t len) {
  if (len < sizeof(*ip) || ip->version != 4 || ip->ihl < 5) return V_DROP;
  if (len < ip->ihl * 4u) return V_DROP;
  if (ip->frag_off & 0xff3f) return V_FRAGMENT;
  return V_ACCEPT;
}
