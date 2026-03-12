import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  TextInput,
  TouchableOpacity,
  StyleSheet,
  ScrollView,
  Alert,
  Switch,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useUserStore } from '../store/userStore';
import { apiService } from '../services/api';
import { FirefliesStatus } from '../types';
import { LoadingOverlay } from '../components/LoadingOverlay';
import { Colors, Spacing, Typography, BorderRadius } from '../constants/design';

export default function ProfileScreen() {
  const user = useUserStore((state) => state.user);
  const clearUser = useUserStore((state) => state.clearUser);
  const [loading, setLoading] = useState(false);
  const [ffStatus, setFfStatus] = useState<FirefliesStatus | null>(null);

  useEffect(() => {
    if (user) {
      apiService.getFirefliesStatus(user.id).then(setFfStatus).catch(() => {});
    }
  }, [user]);

  if (!user) {
    return null;
  }

  const handleLogout = () => {
    Alert.alert(
      'Logout',
      'Are you sure you want to logout?',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Logout',
          style: 'destructive',
          onPress: async () => {
            await clearUser();
            router.replace('/onboarding');
          },
        },
      ]
    );
  };

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      <ScrollView contentContainerStyle={styles.scrollContent}>
        {/* Profile Header */}
        <View style={styles.profileHeader}>
          <View style={styles.avatarLarge}>
            <Ionicons name="person" size={48} color="#FFFFFF" />
          </View>
          <Text style={styles.userName}>{user.name}</Text>
          {user.city && <Text style={styles.userInfo}>{user.city}</Text>}
          {user.current_role && <Text style={styles.userInfo}>{user.current_role}</Text>}
        </View>

        {/* Settings Sections */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>Preferences</Text>
          
          <View style={styles.settingItem}>
            <View style={styles.settingInfo}>
              <Ionicons name="mic-outline" size={20} color="#2C3E50" />
              <Text style={styles.settingLabel}>Preferred Mode</Text>
            </View>
            <Text style={styles.settingValue}>
              {user.preferred_mode === 'voice' ? 'Voice' : 'Text'}
            </Text>
          </View>

          <View style={styles.settingItem}>
            <View style={styles.settingInfo}>
              <Ionicons name="people-outline" size={20} color="#2C3E50" />
              <Text style={styles.settingLabel}>Open to Introductions</Text>
            </View>
            <Switch
              value={user.open_to_intros}
              onValueChange={(value) => {
                // TODO: Update user preferences via API
                console.log('Open to intros:', value);
              }}
              trackColor={{ false: '#E0E0E0', true: '#4A90E2' }}
            />
          </View>
        </View>

        {/* Context Section - No Analytics */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>Context, not performance</Text>
          
          {user.city && (
            <View style={styles.contextItem}>
              <Text style={styles.contextLabel}>Where I am</Text>
              <Text style={styles.contextValue}>{user.city}</Text>
            </View>
          )}
          
          {user.current_role && (
            <View style={styles.contextItem}>
              <Text style={styles.contextLabel}>What I'm mostly doing these days</Text>
              <Text style={styles.contextValue}>{user.current_role}</Text>
            </View>
          )}
          
          {user.intent && (
            <View style={styles.contextItem}>
              <Text style={styles.contextLabel}>What's on my mind</Text>
              <Text style={styles.contextValue}>{user.intent}</Text>
            </View>
          )}
        </View>

        {/* Fireflies Integration */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>Integrations</Text>
          <TouchableOpacity
            style={styles.settingItem}
            onPress={() => router.push('/network')}
          >
            <View style={styles.settingInfo}>
              <Ionicons name="mic-outline" size={20} color={Colors.accent} />
              <View>
                <Text style={styles.settingLabel}>Fireflies.ai</Text>
                <Text style={styles.ffStatusText}>
                  {ffStatus?.connected
                    ? `Connected \u00B7 ${ffStatus.transcript_count || 0} meetings synced`
                    : 'Connect to build your network from meetings'}
                </Text>
              </View>
            </View>
            <Ionicons name="chevron-forward" size={18} color="#7F8C8D" />
          </TouchableOpacity>
        </View>

        {/* Logout */}
        <TouchableOpacity style={styles.logoutButton} onPress={handleLogout}>
          <Ionicons name="log-out-outline" size={20} color="#E74C3C" />
          <Text style={styles.logoutText}>Logout</Text>
        </TouchableOpacity>

        {/* Version */}
        <Text style={styles.versionText}>Version 1.0.0</Text>
      </ScrollView>

      <LoadingOverlay visible={loading} />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F8F9FA',
  },
  scrollContent: {
    padding: 16,
  },
  profileHeader: {
    alignItems: 'center',
    paddingVertical: 24,
    backgroundColor: '#FFFFFF',
    borderRadius: 12,
    marginBottom: 16,
  },
  avatarLarge: {
    width: 96,
    height: 96,
    borderRadius: 48,
    backgroundColor: '#4A90E2',
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 16,
  },
  userName: {
    fontSize: 24,
    fontWeight: '700',
    color: '#2C3E50',
    marginBottom: 4,
  },
  userInfo: {
    fontSize: 14,
    color: '#7F8C8D',
    marginBottom: 2,
  },
  section: {
    backgroundColor: '#FFFFFF',
    borderRadius: 12,
    padding: 16,
    marginBottom: 16,
  },
  sectionTitle: {
    fontSize: 16,
    fontWeight: '600',
    color: '#2C3E50',
    marginBottom: 12,
  },
  settingItem: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: '#F0F0F0',
  },
  settingInfo: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  settingLabel: {
    fontSize: 14,
    color: '#2C3E50',
  },
  settingValue: {
    fontSize: 14,
    color: '#7F8C8D',
  },
  aboutText: {
    fontSize: 14,
    color: '#2C3E50',
    lineHeight: 20,
  },
  linkItem: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 12,
    gap: 12,
  },
  contextItem: {
    marginBottom: Spacing.md,
  },
  contextLabel: {
    fontSize: Typography.sizes.label,
    color: Colors.text.secondary,
    marginBottom: 4,
  },
  contextValue: {
    fontSize: Typography.sizes.base,
    color: Colors.text.primary,
    lineHeight: Typography.sizes.base * Typography.lineHeights.chat,
  },
  ffStatusText: {
    fontSize: 12,
    color: '#7F8C8D',
    marginTop: 2,
  },
  logoutButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#FFFFFF',
    padding: 16,
    borderRadius: 12,
    marginBottom: 16,
    gap: 8,
  },
  logoutText: {
    fontSize: 16,
    fontWeight: '600',
    color: '#E74C3C',
  },
  versionText: {
    fontSize: 12,
    color: '#95A5A6',
    textAlign: 'center',
  },
});
