package sender

import (
	"regexp"
	"strings"
)

var softbouncestrs = []string{
	"quota",
	"overquota",
	"storage",
	"disk space",
	"mailbox size",
	"is full",
	"mailbox currently unavailable",
	"queue file write error",
	"insufficient disk space",
	"can't create data file",
	"mailbox full",
	"account is full",
	"out of disk space",
	"frozen mailbox",
	"user inbox over mail",
	"boite du destinataire pleine",
	"caixa postal cheia",
	"mailbox limit exeeded",
	"inbox full",
	"not enough space",
	"message store failed",
	"message size exceeds",
	"message too large",
	"server selected unsupported protocol version",
}

func isSoftBounce(msg string) bool {
	msg = strings.ToLower(msg)
	for _, str := range softbouncestrs {
		if strings.Contains(msg, str) {
			return true
		}
	}
	return false
}

var bouncere = []*regexp.Regexp{
	regexp.MustCompile(`\broute\b`),
	regexp.MustCompile(`\bunroutable\b`),
	regexp.MustCompile(`\bunrouteable\b`),
	regexp.MustCompile(`\brelay(ing)?`),
	regexp.MustCompile(`bad sequence`),
	regexp.MustCompile(`unable to resolve domain`),
	regexp.MustCompile(`syntax error`),
	regexp.MustCompile(`^[45]\.1\.2`),
	regexp.MustCompile(`^[45]\.3\.5`),
	regexp.MustCompile(`^[45]\.4\.4`),
	regexp.MustCompile(`^[45]\.4\.6`),
	regexp.MustCompile(`(user|mailbox|recipient|rcpt|local part|address|account|mail drop|ad(d?)ressee) (has|has been|is)? *(currently|temporarily +)?(disabled|expired|inactive|not activated)`),
	regexp.MustCompile(`(no such|bad|invalid|unknown|illegal|unavailable) (local+)?(user|mailbox|recipient|rcpt|local part|address|account|mail drop|ad(d?)ressee)`),
	regexp.MustCompile(`(user|mailbox|recipient|rcpt|local part|address|account|mail drop|ad(d?)ressee) +(\S+@\S+ +)?(not a +)?(valid|not known|not here|not found|does not exist|bad|invalid|unknown|illegal|unavailable)`),
	regexp.MustCompile(`\S+@\S+ +(is +)?(not a +)?(valid|not known|not here|not found|does not exist|bad|invalid|unknown|illegal|unavailable)`),
	regexp.MustCompile(`no mailbox here by that name`),
	regexp.MustCompile(`my badrcptto list`),
	regexp.MustCompile(`invalid e-mail address`),
	regexp.MustCompile(`not our customer`),
	regexp.MustCompile(`no longer (valid|available)`),
	regexp.MustCompile(`have a \S+ account`),
	regexp.MustCompile(`^[45]\.1\.1`),
}

var policyBlockRE = regexp.MustCompile(`(?i)\b(5\.7\.[0-9]+|block(ed|list|listed)?|blacklist(ed)?|spam|policy|not authori[sz]ed|access denied|prohibited|spf|dkim|dmarc)\b`)

func isPermanentPolicyBlock(code int, msg string) bool {
	return code >= 500 && code < 600 && policyBlockRE.MatchString(msg)
}

func isHardBounce(id, email, ip, msg, msglower string) bool {
	for _, r := range bouncere {
		if r.FindString(msglower) != "" {
			trace.Printf("%s:TRACE:%s:%s:Message '%s' matched '%s'", id, email, ip, msg, r)
			return true
		}
	}

	return false
}
