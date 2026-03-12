import React, { useState, useEffect, useCallback } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  ScrollView,
  RefreshControl,
  Alert,
  TextInput,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useUserStore } from '../store/userStore';
import { apiService } from '../services/api';
import { FirefliesContact, FirefliesStatus } from '../types';
import { LoadingOverlay } from '../components/LoadingOverlay';
import { Colors, Spacing, Typography } from '../constants/design';

function formatDuration(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${mins}m`;
}

function formatDate(dateValue: string | number | undefined): string {
  if (!dateValue) return '';
  try {
    const d = typeof dateValue === 'number' ? new Date(dateValue) : new Date(dateValue);
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  } catch {
    return '';
  }
}

function getStrengthColor(meetingCount: number): string {
  if (meetingCount >= 10) return '#6B8E76';
  if (meetingCount >= 5) return Colors.accent;
  if (meetingCount >= 2) return Colors.accentLight;
  return Colors.text.tertiary;
}

export default function NetworkScreen() {
  const user = useUserStore((state) => state.user);
  const [status, setStatus] = useState<FirefliesStatus | null>(null);
  const [contacts, setContacts] = useState<FirefliesContact[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<'meeting_count' | 'last_meeting_date'>('meeting_count');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [connecting, setConnecting] = useState(false);

  useEffect(() => {
    if (user) loadData();
  }, [user]);

  const loadData = async (isRefresh = false) => {
    if (!user) return;
    if (isRefresh) setRefreshing(true);
    else setLoading(true);

    try {
      const ffStatus = await apiService.getFirefliesStatus(user.id);
      setStatus(ffStatus);

      if (ffStatus.connected) {
        const networkData = await apiService.getNetwork(user.id, sortBy);
        setContacts(networkData.contacts);
      }
    } catch (error) {
      console.error('Failed to load network:', error);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  const handleConnect = async () => {
    if (!user || !apiKeyInput.trim()) return;
    setConnecting(true);
    try {
      const result = await apiService.connectFireflies(user.id, apiKeyInput.trim());
      if (result.success) {
        setApiKeyInput('');
        Alert.alert('Connected', `Fireflies account connected for ${result.fireflies_user.email}. Syncing your meetings now...`);
        handleSync();
        loadData();
      }
    } catch (error: any) {
      Alert.alert('Connection Failed', error?.response?.data?.detail || 'Invalid API key or connection error.');
    } finally {
      setConnecting(false);
    }
  };

  const handleSync = async () => {
    if (!user) return;
    setSyncing(true);
    try {
      const result = await apiService.syncFireflies(user.id);
      Alert.alert('Sync Complete', `Synced ${result.transcripts_synced} transcripts, found ${result.contacts_found} contacts.`);
      loadData();
    } catch (error) {
      Alert.alert('Sync Error', 'Failed to sync transcripts. Please try again.');
    } finally {
      setSyncing(false);
    }
  };

  const filteredContacts = contacts.filter((c) =>
    c.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  if (!user) return null;

  // Not connected state
  if (status && !status.connected) {
    return (
      <SafeAreaView style={styles.container} edges={['bottom']}>
        <ScrollView contentContainerStyle={styles.connectContainer}>
          <View style={styles.connectCard}>
            <View style={styles.connectIconWrap}>
              <Ionicons name="mic-outline" size={40} color={Colors.accent} />
            </View>
            <Text style={styles.connectTitle}>Connect Your Meetings</Text>
            <Text style={styles.connectSubtitle}>
              Link your Fireflies.ai account to automatically build profiles of the people you talk to. We'll analyze your conversations to surface who you know, how well, and what they bring to the table.
            </Text>
            <TextInput
              style={styles.apiKeyInput}
              placeholder="Paste your Fireflies API key"
              placeholderTextColor={Colors.text.placeholder}
              value={apiKeyInput}
              onChangeText={setApiKeyInput}
              secureTextEntry
              autoCapitalize="none"
            />
            <TouchableOpacity
              style={[styles.connectButton, !apiKeyInput.trim() && styles.connectButtonDisabled]}
              onPress={handleConnect}
              disabled={!apiKeyInput.trim() || connecting}
            >
              {connecting ? (
                <Text style={styles.connectButtonText}>Connecting...</Text>
              ) : (
                <>
                  <Ionicons name="link-outline" size={18} color="#FFFFFF" />
                  <Text style={styles.connectButtonText}>Connect Fireflies</Text>
                </>
              )}
            </TouchableOpacity>
            <Text style={styles.apiKeyHint}>
              Find your API key at fireflies.ai/api
            </Text>
          </View>
        </ScrollView>
        <LoadingOverlay visible={loading} />
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      {/* Search and Sort Bar */}
      <View style={styles.topBar}>
        <View style={styles.searchWrap}>
          <Ionicons name="search-outline" size={16} color={Colors.text.tertiary} />
          <TextInput
            style={styles.searchInput}
            placeholder="Search your network..."
            placeholderTextColor={Colors.text.placeholder}
            value={searchQuery}
            onChangeText={setSearchQuery}
          />
        </View>
        <TouchableOpacity
          style={styles.sortButton}
          onPress={() => {
            const next = sortBy === 'meeting_count' ? 'last_meeting_date' : 'meeting_count';
            setSortBy(next);
            if (user) apiService.getNetwork(user.id, next).then((d) => setContacts(d.contacts));
          }}
        >
          <Ionicons name="swap-vertical-outline" size={18} color={Colors.accent} />
        </TouchableOpacity>
        <TouchableOpacity style={styles.syncButton} onPress={handleSync} disabled={syncing}>
          <Ionicons name="refresh-outline" size={18} color={syncing ? Colors.text.tertiary : Colors.accent} />
        </TouchableOpacity>
      </View>

      {/* Stats bar */}
      {status?.connected && (
        <View style={styles.statsBar}>
          <View style={styles.statItem}>
            <Text style={styles.statNumber}>{contacts.length}</Text>
            <Text style={styles.statLabel}>People</Text>
          </View>
          <View style={styles.statDivider} />
          <View style={styles.statItem}>
            <Text style={styles.statNumber}>{status.transcript_count || 0}</Text>
            <Text style={styles.statLabel}>Meetings</Text>
          </View>
          <View style={styles.statDivider} />
          <View style={styles.statItem}>
            <Text style={styles.statNumber}>
              {status.last_synced_at ? formatDate(status.last_synced_at) : 'Never'}
            </Text>
            <Text style={styles.statLabel}>Last Synced</Text>
          </View>
        </View>
      )}

      {/* Contact List */}
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => loadData(true)} />}
      >
        {filteredContacts.length === 0 ? (
          <View style={styles.emptyState}>
            <Ionicons name="people-outline" size={48} color={Colors.text.placeholder} />
            <Text style={styles.emptyTitle}>
              {searchQuery ? 'No matching contacts' : 'No contacts yet'}
            </Text>
            <Text style={styles.emptySubtitle}>
              {searchQuery
                ? 'Try a different search term'
                : 'Tap the sync button to pull your latest meetings'}
            </Text>
          </View>
        ) : (
          filteredContacts.map((contact) => (
            <TouchableOpacity
              key={contact.id}
              style={styles.contactCard}
              onPress={() =>
                router.push({
                  pathname: '/contact-profile',
                  params: { contactId: contact.id, contactName: contact.name },
                })
              }
              activeOpacity={0.7}
            >
              <View style={styles.contactLeft}>
                <View style={[styles.avatar, { borderColor: getStrengthColor(contact.meeting_count) }]}>
                  <Text style={styles.avatarText}>
                    {contact.name.charAt(0).toUpperCase()}
                  </Text>
                </View>
                <View style={styles.contactInfo}>
                  <Text style={styles.contactName}>{contact.name}</Text>
                  <Text style={styles.contactMeta}>
                    {contact.meeting_count} meeting{contact.meeting_count !== 1 ? 's' : ''}
                    {contact.total_duration_seconds > 0 && ` \u00B7 ${formatDuration(contact.total_duration_seconds)}`}
                  </Text>
                  {contact.last_meeting_date && (
                    <Text style={styles.contactDate}>
                      Last: {formatDate(contact.last_meeting_date)}
                    </Text>
                  )}
                </View>
              </View>
              <View style={styles.contactRight}>
                <View style={[styles.strengthDot, { backgroundColor: getStrengthColor(contact.meeting_count) }]} />
                <Ionicons name="chevron-forward" size={16} color={Colors.text.tertiary} />
              </View>
            </TouchableOpacity>
          ))
        )}
      </ScrollView>

      <LoadingOverlay visible={loading} message="Loading your network..." />
      <LoadingOverlay visible={syncing} message="Syncing meetings..." />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: Colors.background,
  },
  connectContainer: {
    flex: 1,
    justifyContent: 'center',
    padding: Spacing.screenPadding,
  },
  connectCard: {
    backgroundColor: '#FFFFFF',
    borderRadius: 16,
    padding: 28,
    alignItems: 'center',
  },
  connectIconWrap: {
    width: 72,
    height: 72,
    borderRadius: 36,
    backgroundColor: Colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 20,
  },
  connectTitle: {
    fontSize: Typography.sizes.headline,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
    marginBottom: 12,
    textAlign: 'center',
  },
  connectSubtitle: {
    fontSize: Typography.sizes.helper,
    color: Colors.text.secondary,
    lineHeight: Typography.sizes.helper * Typography.lineHeights.helper,
    textAlign: 'center',
    marginBottom: 24,
  },
  apiKeyInput: {
    width: '100%',
    padding: 14,
    borderWidth: 1,
    borderColor: Colors.surface,
    borderRadius: 10,
    fontSize: Typography.sizes.base,
    color: Colors.text.primary,
    backgroundColor: Colors.background,
    marginBottom: 16,
  },
  connectButton: {
    width: '100%',
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: Colors.accent,
    padding: 14,
    borderRadius: 12,
    gap: 8,
  },
  connectButtonDisabled: {
    opacity: 0.5,
  },
  connectButtonText: {
    fontSize: Typography.sizes.base,
    fontWeight: Typography.weights.semibold as any,
    color: '#FFFFFF',
  },
  apiKeyHint: {
    fontSize: Typography.sizes.label,
    color: Colors.text.tertiary,
    marginTop: 12,
  },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: Spacing.screenPadding,
    paddingVertical: 10,
    gap: 8,
  },
  searchWrap: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#FFFFFF',
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
    gap: 8,
  },
  searchInput: {
    flex: 1,
    fontSize: Typography.sizes.helper,
    color: Colors.text.primary,
    padding: 0,
  },
  sortButton: {
    width: 36,
    height: 36,
    borderRadius: 10,
    backgroundColor: '#FFFFFF',
    alignItems: 'center',
    justifyContent: 'center',
  },
  syncButton: {
    width: 36,
    height: 36,
    borderRadius: 10,
    backgroundColor: '#FFFFFF',
    alignItems: 'center',
    justifyContent: 'center',
  },
  statsBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-around',
    marginHorizontal: Spacing.screenPadding,
    backgroundColor: '#FFFFFF',
    borderRadius: 12,
    padding: 12,
    marginBottom: 8,
  },
  statItem: {
    alignItems: 'center',
  },
  statNumber: {
    fontSize: Typography.sizes.base,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
  },
  statLabel: {
    fontSize: Typography.sizes.label,
    color: Colors.text.tertiary,
    marginTop: 2,
  },
  statDivider: {
    width: 1,
    height: 24,
    backgroundColor: Colors.surface,
  },
  scrollContent: {
    padding: Spacing.screenPadding,
    paddingTop: 8,
    flexGrow: 1,
  },
  emptyState: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingTop: 60,
  },
  emptyTitle: {
    fontSize: Typography.sizes.subheadline,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
    marginTop: 12,
  },
  emptySubtitle: {
    fontSize: Typography.sizes.helper,
    color: Colors.text.secondary,
    textAlign: 'center',
    marginTop: 6,
  },
  contactCard: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: '#FFFFFF',
    borderRadius: 12,
    padding: 14,
    marginBottom: 8,
  },
  contactLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
  },
  avatar: {
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: Colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 2,
  },
  avatarText: {
    fontSize: Typography.sizes.subheadline,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
  },
  contactInfo: {
    marginLeft: 12,
    flex: 1,
  },
  contactName: {
    fontSize: Typography.sizes.base,
    fontWeight: Typography.weights.medium as any,
    color: Colors.text.primary,
    marginBottom: 2,
  },
  contactMeta: {
    fontSize: Typography.sizes.label,
    color: Colors.text.secondary,
  },
  contactDate: {
    fontSize: Typography.sizes.label,
    color: Colors.text.tertiary,
    marginTop: 1,
  },
  contactRight: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  strengthDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
});
